#!/usr/bin/env python3
import json
import re
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

from Crypto.Cipher import AES
from Crypto.Protocol.KDF import PBKDF2

UNVERIFIED_SSL_CONTEXT = ssl._create_unverified_context()

BASE = Path('/Users/ruoyu/.codex/automations/trae-2')
DRAFTS = BASE / 'drafts_table.md'
MANUAL = BASE / 'manual_send_log.md'
PROCESSED = BASE / 'processed.md'
CHROME_PROFILE = Path.home() / 'Library/Application Support/Google/Chrome/Default'
BASE_URL = 'https://forum.trae.cn'
SUFFIX = '\u5982\u679c\u540e\u9762\u8981\u505a\u7ec4\u4f1a\u5c55\u793a\uff0c\u5efa\u8bae\u518d\u8865\u4e00\u5f20\u201c\u5931\u8d25\u6837\u672c\u2192\u590d\u6d3b\u5206\u652f\u2192\u7ed3\u679c\u53d8\u5316\u201d\u7684\u603b\u89c8\u56fe\uff0c\u8fd9\u6837\u89c2\u4f17\u4f1a\u66f4\u5bb9\u6613\u4e00\u773c\u770b\u61c2\u3002'


def final_status_cell(line: str) -> str:
    if not line.startswith('|'):
        return ''
    status_end = line.rfind('|')
    status_start = line[:status_end].rfind('|')
    if status_start < 0 or status_end <= status_start:
        return ''
    return line[status_start + 1:status_end].strip()


def parse_row(line: str, line_num: int):
    parts = line.split('|', 6)
    title = parts[5].strip() if len(parts) > 5 else ''
    url = parts[2].strip() if len(parts) > 2 else ''
    m = re.search(r'/topic/(\d+)', line)
    topic_id = m.group(1) if m else None
    status_end = line.rfind('|')
    status_start = line[:status_end].rfind('|')
    comment_end = line[:status_start].rfind('|')
    comment = line[comment_end + 1:status_start].strip() if comment_end >= 0 else ''
    return {
        'line_num': line_num,
        'topic_id': topic_id,
        'title': title,
        'url': url,
        'comment': comment,
    }


def read_cookies():
    res = subprocess.run(
        ['security', 'find-generic-password', '-w', '-s', 'Chrome Safe Storage'],
        capture_output=True,
        text=True,
        check=True,
    )
    password = res.stdout.strip()
    if not password:
        raise RuntimeError('Chrome Safe Storage password not found')
    key = PBKDF2(password, b'saltysalt', dkLen=16, count=1003)

    def decrypt(enc: bytes) -> str:
        if not enc:
            return ''
        if enc[:3] in (b'v10', b'v11'):
            cipher = AES.new(key, AES.MODE_CBC, b' ' * 16)
            data = cipher.decrypt(enc[3:])
            pad = data[-1]
            if 1 <= pad <= 16:
                data = data[:-pad]
            text = data.decode('latin-1', errors='replace')
            runs = re.findall(r'[A-Za-z0-9%+/=_-]{8,}', text)
            return max(runs, key=len) if runs else text
        return enc.decode('utf-8', errors='replace')

    work = Path(tempfile.mkdtemp(prefix='chrome_cookies_'))
    for suffix in ['', '-wal', '-shm']:
        src = CHROME_PROFILE / f'Cookies{suffix}'
        if src.exists():
            shutil.copy2(src, work / src.name)
    conn = sqlite3.connect(f'file:{work / "Cookies"}?mode=ro', uri=True)
    cur = conn.cursor()
    cur.execute(
        "SELECT name, value, encrypted_value FROM cookies WHERE host_key=? AND name IN ('_forum_session','_t')",
        ('forum.trae.cn',),
    )
    rows = cur.fetchall()
    conn.close()
    cookies = {name: (value if value else decrypt(enc)) for name, value, enc in rows}
    missing = [k for k in ('_forum_session', '_t') if k not in cookies]
    if missing:
        raise RuntimeError(f'missing cookies: {missing}')
    return cookies


def make_headers(cookies):
    return {
        'Cookie': f"_forum_session={cookies['_forum_session']}; _t={cookies['_t']}",
        'User-Agent': 'Mozilla/5.0',
        'Accept': 'application/json, text/html, */*',
    }


def get_json(url, headers):
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30, context=UNVERIFIED_SSL_CONTEXT) as resp:
        return resp.status, json.loads(resp.read().decode('utf-8', errors='replace'))


def search_topic_by_title(title, headers):
    url = f"{BASE_URL}/search.json?q={urllib.parse.quote(title)}"
    _, payload = get_json(url, headers)
    topics = payload.get('topics', [])
    if not topics:
        return None
    # Prefer an exact or prefix match against both title and fancy_title.
    title_lower = title.strip()
    for item in topics:
        for key in ('title', 'fancy_title'):
            candidate = str(item.get(key, '')).strip()
            if not candidate:
                continue
            if candidate == title_lower or candidate.startswith(title_lower) or title_lower in candidate:
                return item
    return topics[0]


def resolve_actual_topic_id(row, headers):
    candidate = row['topic_id']
    if candidate:
        try:
            get_json(f'{BASE_URL}/t/{candidate}.json', headers)
            return int(candidate)
        except urllib.error.HTTPError:
            pass
    found = search_topic_by_title(row['title'], headers)
    if found and found.get('id'):
        return int(found['id'])
    raise RuntimeError(f'unable to resolve topic for line {row["line_num"]}: {row["title"]}')


def choose_post_id(resp):
    if isinstance(resp.get('pending_post'), dict) and resp['pending_post'].get('id') is not None:
        return resp['pending_post']['id']
    if isinstance(resp.get('post'), dict) and resp['post'].get('id') is not None:
        return resp['post']['id']
    for key in ('post_id', 'id'):
        if resp.get(key) is not None:
            return resp[key]
    return None


def choose_pending_count(resp):
    if resp.get('pending_count') is not None:
        return resp['pending_count']
    if isinstance(resp.get('pending_post'), dict) and resp['pending_post'].get('pending_count') is not None:
        return resp['pending_post']['pending_count']
    if isinstance(resp.get('post'), dict) and resp['post'].get('pending_count') is not None:
        return resp['post']['pending_count']
    return 1


def update_drafts_table(line_num, new_status):
    content = DRAFTS.read_text()
    lines = content.splitlines()
    idx = line_num - 1
    line = lines[idx]
    status_end = line.rfind('|')
    status_start = line[:status_end].rfind('|')
    if status_start < 0 or status_end <= status_start:
        raise RuntimeError(f'could not locate final status cell at line {line_num}')
    lines[idx] = line[:status_start + 1] + ' ' + new_status + ' ' + line[status_end:]
    DRAFTS.write_text('\n'.join(lines) + '\n')


def append_record(path: Path, record: str):
    text = path.read_text() if path.exists() else ''
    lines = text.splitlines()
    if lines and lines[-1].strip() == '|':
        lines.insert(len(lines) - 1, record)
    else:
        lines.append(record)
    path.write_text('\n'.join(lines) + '\n')


def parse_entries(lines):
    entries = []
    for i, line in enumerate(lines):
        status = final_status_cell(line)
        if not status.startswith('草稿已生成并写入 drafts_table.md，未发布'):
            continue
        entries.append(parse_row(line, i + 1))
    return entries


def reconcile_entries(lines, entries):
    r2 = subprocess.run(
        ['grep', '-nE', r'\| 草稿已生成并写入 drafts_table\.md，未发布[^|]*\|$', str(DRAFTS)],
        capture_output=True,
        text=True,
        check=True,
    )
    grep_lines = set()
    for gline in r2.stdout.strip().split('\n'):
        if gline:
            grep_lines.add(int(gline.split(':', 1)[0]))
    parsed_lines = {e['line_num'] for e in entries}
    missed = sorted(grep_lines - parsed_lines)
    if missed:
        for ln in missed:
            missed_line = lines[ln - 1]
            entries.append(parse_row(missed_line, ln))
    entries.sort(key=lambda e: e['line_num'])
    parsed_lines = {e['line_num'] for e in entries}
    missed = sorted(grep_lines - parsed_lines)
    extra = sorted(parsed_lines - grep_lines)
    if missed or extra:
        raise RuntimeError(f'line-number reconciliation failed: missed={missed[:10]} extra={extra[:10]}')
    return entries


def make_status(post_id, pending_count):
    return f'已提交待审；post_id={post_id}；pending_count={pending_count}'


def update_logs(actual_topic_id, row, post_id, pending_count):
    status = make_status(post_id, pending_count)
    timestamp = datetime.now().astimezone().isoformat(timespec='milliseconds')
    manual_line = (
        f'{timestamp} | line={row["line_num"]} | topic={actual_topic_id} | '
        f'url={BASE_URL}/t/topic/{actual_topic_id}/1 | post_id={post_id} | status={status}'
    )
    processed_line = (
        f'- {timestamp} | topic={actual_topic_id} | '
        f'url={BASE_URL}/t/topic/{actual_topic_id}/1 | post_id={post_id} | '
        f'status={status} | batch-poster'
    )
    append_record(MANUAL, manual_line)
    append_record(PROCESSED, processed_line)


def ensure_preflight(headers, topic_id):
    status, current = get_json(f'{BASE_URL}/session/current.json', headers)
    status2, topic = get_json(f'{BASE_URL}/t/{topic_id}.json', headers)
    status3, csrf = get_json(f'{BASE_URL}/session/csrf.json', headers)
    current_user = current.get('current_user', {})
    title = topic.get('title')
    if not title and isinstance(topic.get('details'), dict):
        title = topic['details'].get('title')
    if not csrf.get('csrf'):
        raise RuntimeError('csrf token missing')
    return current_user, title, csrf['csrf']


def post_comment(headers, topic_id, csrf_token, comment):
    payload = json.dumps({'topic_id': topic_id, 'raw': comment}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(f'{BASE_URL}/posts.json', data=payload, method='POST')
    req.add_header('Cookie', headers['Cookie'])
    req.add_header('Content-Type', 'application/json')
    req.add_header('X-CSRF-Token', csrf_token)
    req.add_header('X-Requested-With', 'XMLHttpRequest')
    req.add_header('Origin', BASE_URL)
    req.add_header('Referer', f'{BASE_URL}/t/topic/{topic_id}/1')
    req.add_header('User-Agent', headers['User-Agent'])
    try:
        with urllib.request.urlopen(req, timeout=30, context=UNVERIFIED_SSL_CONTEXT) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            return resp.status, json.loads(body)
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')
        try:
            payload = json.loads(body)
        except Exception:
            payload = {'raw_body': body}
        payload['_http_status'] = e.code
        return e.code, payload


def future_silenced(username, headers):
    try:
        _, user_payload = get_json(f'{BASE_URL}/u/{username}.json', headers)
    except Exception:
        return None
    user = user_payload.get('user', {})
    silenced_till = user.get('silenced_till')
    if not silenced_till:
        return None
    try:
        # Compare against aware UTC time.
        from datetime import timezone
        dt = datetime.fromisoformat(silenced_till.replace('Z', '+00:00'))
        if dt > datetime.now(timezone.utc):
            return user
    except Exception:
        return user if silenced_till else None
    return None


def build_comment(raw):
    text = raw.rstrip()
    if re.search(r'https?://\S+$', text):
        text = text + ' ' + SUFFIX
    return text


def main():
    content = DRAFTS.read_text()
    lines = content.splitlines()
    entries = parse_entries(lines)
    entries = reconcile_entries(lines, entries)
    if not entries:
        print('[SILENT]')
        return 0

    row = entries[0]
    cookies = read_cookies()
    headers = make_headers(cookies)

    actual_topic_id = resolve_actual_topic_id(row, headers)
    current_user, topic_title, csrf_token = ensure_preflight(headers, actual_topic_id)
    if not current_user.get('username'):
        raise RuntimeError('current session missing username')

    comment = build_comment(row['comment'])
    http_status, resp = post_comment(headers, actual_topic_id, csrf_token, comment)
    if http_status // 100 != 2:
        username = current_user.get('username')
        if username:
            silenced = future_silenced(username, headers)
            if silenced is not None:
                raise RuntimeError(
                    f'account silenced: username={username} silenced_till={silenced.get("silenced_till")} '
                    f'reason={silenced.get("silence_reason")}'
                )
        raise RuntimeError(f'post failed: http={http_status} body={json.dumps(resp, ensure_ascii=False)[:1000]}')

    post_id = choose_post_id(resp)
    pending_count = choose_pending_count(resp)
    if post_id is None:
        raise RuntimeError(f'could not determine post_id from response: {json.dumps(resp, ensure_ascii=False)[:1000]}')

    status = make_status(post_id, pending_count)
    update_drafts_table(row['line_num'], status)
    update_logs(actual_topic_id, row, post_id, pending_count)

    # Re-read and re-count from disk after writeback.
    new_content = DRAFTS.read_text()
    new_lines = new_content.splitlines()
    new_entries = reconcile_entries(new_lines, parse_entries(new_lines))
    remaining = len(new_entries)
    next_entry = new_entries[0] if new_entries else None

    result = {
        'topic_id': actual_topic_id,
        'title': topic_title,
        'line_num': row['line_num'],
        'post_id': post_id,
        'pending_count': pending_count,
        'remaining': remaining,
        'next_line_num': next_entry['line_num'] if next_entry else None,
        'next_topic_id': next_entry['topic_id'] if next_entry else None,
        'next_title': next_entry['title'] if next_entry else None,
        'comment_preview': comment[:120],
        'http_status': http_status,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

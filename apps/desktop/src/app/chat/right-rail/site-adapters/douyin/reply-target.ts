import {
  DOUYIN_LIVE_EVENT_SELECTORS,
  DOUYIN_LIVE_TEXT_SELECTORS,
  DOUYIN_LIVE_USER_SELECTORS,
  type DouyinReplyTargetCandidate,
  type DouyinReplyTargetFingerprint,
  type DouyinReplyTargetResult
} from './types'

function clean(value: unknown): string {
  return String(value || '')
    .normalize('NFKC')
    .replace(/\s+/g, ' ')
    .trim()
}

function candidateFromElement(element: Element): DouyinReplyTargetCandidate {
  const userSelector = DOUYIN_LIVE_USER_SELECTORS.join(',')
  const textSelector = DOUYIN_LIVE_TEXT_SELECTORS.join(',')
  const userElement = element.querySelector(userSelector)
  const userName = clean(userElement?.textContent)
  const explicitText = clean(element.querySelector(textSelector)?.textContent)
  const wholeText = clean(element.textContent)

  const text =
    explicitText || (userName && wholeText.startsWith(userName) ? clean(wholeText.slice(userName.length)) : wholeText)

  return {
    authorId: clean(
      element.getAttribute('data-user-id') ||
        element.getAttribute('data-uid') ||
        userElement?.getAttribute('data-user-id') ||
        userElement?.getAttribute('data-uid')
    ),
    element,
    sourceId: clean(
      element.getAttribute('data-message-id') ||
        element.getAttribute('data-log-id') ||
        element.getAttribute('data-id') ||
        element.id
    ),
    text,
    userName
  }
}

function exactCandidateMatch(
  candidate: DouyinReplyTargetCandidate,
  fingerprint: DouyinReplyTargetFingerprint
): boolean {
  return (
    candidate.text === clean(fingerprint.text) &&
    candidate.userName === clean(fingerprint.userName) &&
    (!fingerprint.authorId || candidate.authorId === clean(fingerprint.authorId))
  )
}

export function findDouyinReplyTarget(
  root: ParentNode,
  fingerprint: DouyinReplyTargetFingerprint
): DouyinReplyTargetResult {
  const candidates = Array.from(root.querySelectorAll(DOUYIN_LIVE_EVENT_SELECTORS.join(','))).map(candidateFromElement)

  if (fingerprint.sourceId) {
    const sourceMatches = candidates.filter(candidate => candidate.sourceId === clean(fingerprint.sourceId))

    if (sourceMatches.length === 0) {return { error: 'not-found', ok: false }}

    if (sourceMatches.length > 1) {return { error: 'ambiguous', ok: false }}

    if (!exactCandidateMatch(sourceMatches[0], fingerprint)) {return { error: 'changed', ok: false }}

    return { candidate: sourceMatches[0], ok: true }
  }

  const matches = candidates.filter(candidate => exactCandidateMatch(candidate, fingerprint))

  if (matches.length === 0) {return { error: 'not-found', ok: false }}

  if (matches.length > 1) {return { error: 'ambiguous', ok: false }}

  return { candidate: matches[0], ok: true }
}

/**
 * Tests for electron/update-remote.cjs — the remote-detection helpers that
 * keep passive update checks off the SSH origin for official installs.
 *
 * Run with: node --test electron/update-remote.test.cjs
 * (Wired into npm test:desktop:platforms in package.json.)
 *
 * Why this matters: a public install can carry
 * origin=git@github.com:NousResearch/hermes-agent.git. A background
 * `git fetch origin` then authenticates over SSH and, with a FIDO2/passkey
 * key, triggers an unexplained hardware-touch prompt. isOfficialSshRemote
 * must reliably recognize the official SSH remote (in every URL form,
 * case-insensitively) so the caller can swap in the anonymous HTTPS path —
 * while NOT misclassifying forks, other hosts, or the HTTPS remote (which
 * never prompts and should keep the normal fetch path).
 */

const test = require('node:test')
const assert = require('node:assert/strict')

const {
  PRODUCT_REPO_HTTPS_URL,
  PRODUCT_REPO_CANONICAL,
  canonicalGitHubRemote,
  isSshRemote,
  isProductSshRemote
} = require('./update-remote.cjs')

test('canonicalGitHubRemote normalizes SSH and HTTPS forms to the same value', () => {
  assert.equal(canonicalGitHubRemote('git@github.com:yzhe3778-ai/hermes-agent.git'), PRODUCT_REPO_CANONICAL)
  assert.equal(canonicalGitHubRemote('git@github.com:yzhe3778-ai/hermes-agent'), PRODUCT_REPO_CANONICAL)
  assert.equal(canonicalGitHubRemote('ssh://git@github.com/yzhe3778-ai/hermes-agent.git'), PRODUCT_REPO_CANONICAL)
  assert.equal(canonicalGitHubRemote('https://github.com/yzhe3778-ai/hermes-agent.git'), PRODUCT_REPO_CANONICAL)
  // Case-insensitive: an uppercased owner still canonicalizes to the same repo.
  assert.equal(canonicalGitHubRemote('git@github.com:YZHE3778-AI/hermes-agent.git'), PRODUCT_REPO_CANONICAL)
  // Trailing slashes are stripped.
  assert.equal(canonicalGitHubRemote('https://github.com/yzhe3778-ai/hermes-agent/'), PRODUCT_REPO_CANONICAL)
})

test('canonicalGitHubRemote is empty for falsy input', () => {
  assert.equal(canonicalGitHubRemote(''), '')
  assert.equal(canonicalGitHubRemote(null), '')
  assert.equal(canonicalGitHubRemote(undefined), '')
})

test('isSshRemote detects scp-like and ssh:// forms only', () => {
  assert.equal(isSshRemote('git@github.com:NousResearch/hermes-agent.git'), true)
  assert.equal(isSshRemote('ssh://git@github.com/NousResearch/hermes-agent.git'), true)
  assert.equal(isSshRemote('https://github.com/NousResearch/hermes-agent.git'), false)
  assert.equal(isSshRemote(''), false)
  assert.equal(isSshRemote(null), false)
})

test('isProductSshRemote is true only for the product repo over SSH', () => {
  assert.equal(isProductSshRemote('git@github.com:yzhe3778-ai/hermes-agent.git'), true)
  assert.equal(isProductSshRemote('git@github.com:yzhe3778-ai/hermes-agent'), true)
  assert.equal(isProductSshRemote('ssh://git@github.com/yzhe3778-ai/hermes-agent.git'), true)
  // Case-insensitive owner/repo match.
  assert.equal(isProductSshRemote('git@github.com:YZHE3778-AI/hermes-agent.git'), true)
})

test('isProductSshRemote does NOT match other repos, other hosts, or HTTPS', () => {
  // A fork over SSH belongs to the user — fetching it is their own remote,
  // not the official upstream, so the SSH-avoidance swap must not apply.
  assert.equal(isProductSshRemote('git@github.com:someuser/hermes-agent.git'), false)
  // Same repo name on a different host is not the official repo.
  assert.equal(isProductSshRemote('git@gitlab.com:yzhe3778-ai/hermes-agent.git'), false)
  // HTTPS to the official repo never prompts for SSH/FIDO2, so it keeps the
  // normal fetch path — must not be flagged as an official SSH remote.
  assert.equal(isProductSshRemote('https://github.com/yzhe3778-ai/hermes-agent.git'), false)
  assert.equal(isProductSshRemote(''), false)
  assert.equal(isProductSshRemote(null), false)
})

test('PRODUCT_REPO_HTTPS_URL canonicalizes to PRODUCT_REPO_CANONICAL', () => {
  // Invariant: the URL we substitute in must be the same repo we detect.
  assert.equal(canonicalGitHubRemote(PRODUCT_REPO_HTTPS_URL), PRODUCT_REPO_CANONICAL)
})

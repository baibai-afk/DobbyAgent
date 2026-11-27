const SECRET_PATTERNS: RegExp[] = [
  /AKIA[0-9A-Z]{16}/,
  /\bsk-[a-zA-Z0-9]{20,}\b/,
  /\bsk_live_[a-zA-Z0-9]{20,}\b/,
  /\bsk_test_[a-zA-Z0-9]{20,}\b/,
  /\bsk-ant-[a-zA-Z0-9-]{20,}\b/,
  /-----BEGIN (?:RSA |OPENSSH |EC |DSA )?PRIVATE KEY-----/,
  /\bapi[_-]?key\s*[:=]\s*['"]?[a-zA-Z0-9_\-./+=]{8,}/i,
  /\bsecret[_-]?key\s*[:=]\s*['"]?[a-zA-Z0-9_\-./+=]{8,}/i,
  /\bpassword\s*[:=]\s*['"]?[^\s'"]{6,}/i,
  /\beyJ[a-zA-Z0-9_-]+\.eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+\b/,
  /\bxox[baprs]-[a-zA-Z0-9-]{10,}\b/,
  /\bghp_[a-zA-Z0-9]{20,}\b/,
  /\bgho_[a-zA-Z0-9]{20,}\b/,
];

export function looksLikeSecret(text: string): boolean {
  const sample = text.trim();
  if (!sample) return false;
  return SECRET_PATTERNS.some((re) => re.test(sample));
}

export { SECRET_PATTERNS };

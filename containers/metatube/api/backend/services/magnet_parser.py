import re
import urllib.parse
from typing import Optional


def _normalize_code(code: str) -> str:
  upper = code.upper()
  # FC2
  fc2 = re.match(r"^(FC2)[-_]?(PPV)?[-_]?(\d{5,7})$", upper)
  if fc2:
    ppv = fc2.group(2) or "PPV"
    return f"FC2-{ppv}-{fc2.group(3)}"
  # HEYZO
  heyzo = re.match(r"^(HEYZO)[-_]?(\d{4})$", upper)
  if heyzo:
    return f"HEYZO-{heyzo.group(2)}"
  # General
  normal = re.match(r"^([A-Z]{2,6})-?(\d{2,5})$", upper)
  if normal:
    return f"{normal.group(1)}-{normal.group(2)}"
  return upper


def extract_code_from_text(text: str) -> Optional[str]:
  patterns = [
      re.compile(r"\b([A-Z]{2,6})-?(\d{2,5})\b", re.IGNORECASE),
      re.compile(r"\b(FC2)[-_]?(PPV)?[-_]?(\d{5,7})\b", re.IGNORECASE),
      re.compile(r"\b(HEYZO)[-_]?(\d{4})\b", re.IGNORECASE),
  ]
  for pat in patterns:
    m = pat.search(text)
    if m:
      return _normalize_code(m.group(0))
  return None


def extract_code_from_magnet(magnet: str) -> Optional[str]:
  """Parse magnet, try dn= display name, fallback to whole string."""
  try:
    parsed = urllib.parse.urlparse(magnet)
    dn = urllib.parse.parse_qs(parsed.query).get("dn")
    if dn and dn[0]:
      decoded_dn = urllib.parse.unquote(dn[0])
      code = extract_code_from_text(decoded_dn)
      if code:
        return code
  except Exception:
    pass

  return extract_code_from_text(magnet)

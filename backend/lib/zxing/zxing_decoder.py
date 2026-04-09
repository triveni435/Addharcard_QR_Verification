# D:\joelproject\backend\lib\zxing\zxing_decoder.py
import subprocess
import pathlib
from typing import Optional

JAR_PATH = pathlib.Path(__file__).parent / "javase-3.5.1.jar"

def decode_with_zxing(image_path: str, timeout: int = 12) -> Optional[str]:
    """
    Runs ZXing CommandLineRunner and returns decoded text (first non-empty decoded line) or None.
    Requires Java on PATH and the javase jar located next to this script.
    """
    if not JAR_PATH.exists():
        print("ZXING JAR not found at", JAR_PATH)
        return None

    cmd = [
        "java",
        "-cp",
        str(JAR_PATH),
        "com.google.zxing.client.j2se.CommandLineRunner",
        image_path
    ]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print("ZXing call timed out")
        return None
    except FileNotFoundError as e:
        print("Java not found:", e)
        return None

    if proc.returncode != 0:
        return None

    out = proc.stdout.strip()
    if not out:
        return None

    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if not lines:
        return None

    # Prefer part after colon
    for line in lines:
        if ':' in line:
            parts = line.split(':', 1)
            candidate = parts[1].strip()
            if candidate:
                return candidate

    return max(lines, key=len)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python zxing_decoder.py <image_path>")
        raise SystemExit(2)
    print(decode_with_zxing(sys.argv[1]) or "")

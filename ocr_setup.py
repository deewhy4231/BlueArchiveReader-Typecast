"""Provision only Microsoft's official Korean Windows OCR optional capability."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import tempfile

CAPABILITY = "Language.OCR~~~ko-KR~0.0.1.0"


def probe_ocr() -> dict:
    try:
        from winsdk.windows.globalization import Language
        from winsdk.windows.media.ocr import OcrEngine
        ready = OcrEngine.is_language_supported(Language("ko"))
        return {"state": "ready" if ready else "missing",
                "message": "한국어 OCR 준비 완료" if ready else "Windows 한국어 OCR 기능이 없습니다."}
    except Exception as exc:
        # A missing bundled DLL/library is not a missing Windows language feature.
        return {"state": "error", "message": f"OCR 라이브러리 확인 실패: {exc}"}


def build_install_script(report: Path) -> str:
    destination = str(report).replace("'", "''")
    return f"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'Continue'
$result = @{{ok=$false; restart_needed=$false; message=''}}
try {{
    $cap = Get-WindowsCapability -Online -Name '{CAPABILITY}'
    if ($cap.State -ne 'Installed') {{
        Write-Host 'Installing Korean OCR from Windows Update. Please wait...'
        $installation = Add-WindowsCapability -Online -Name '{CAPABILITY}'
        $result.restart_needed = [bool]$installation.RestartNeeded
    }}
    $verified = Get-WindowsCapability -Online -Name '{CAPABILITY}'
    $result.ok = ($verified.State -eq 'Installed')
    $result.message = 'Windows Korean OCR: ' + $verified.State
}} catch {{
    $result.message = $_.Exception.Message
}}
$result | ConvertTo-Json -Compress | Set-Content -LiteralPath '{destination}' -Encoding UTF8
if ($result.ok) {{ exit 0 }} else {{ exit 1 }}
"""


def install_ocr() -> dict:
    """Elevate only the fixed capability command; UAC is never bypassed.

    Run from a background thread. This may take minutes on Windows Update.
    The PowerShell window remains visible, and no system reboot is performed.
    """
    import win32api
    import win32con
    import win32event
    import win32process
    from win32com.shell import shell, shellcon

    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with tempfile.TemporaryDirectory(prefix="BlueArchiveReader-ocr-") as directory:
        report = Path(directory) / "result.json"
        script = build_install_script(report)
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        try:
            process = shell.ShellExecuteEx(
                fMask=shellcon.SEE_MASK_NOCLOSEPROCESS,
                lpVerb="runas", lpFile=str(powershell),
                lpParameters="-NoProfile -NonInteractive -EncodedCommand " + encoded,
                nShow=win32con.SW_SHOWNORMAL,
            )
        except Exception as exc:
            if getattr(exc, "winerror", None) == 1223 or (exc.args and exc.args[0] == 1223):
                return {"ok": False, "message": "관리자 승인이 취소됐습니다. 시작 버튼으로 다시 시도할 수 있습니다."}
            return {"ok": False, "message": f"Windows OCR 설치를 시작하지 못했습니다: {exc}"}
        handle = process["hProcess"]
        try:
            win32event.WaitForSingleObject(handle, win32event.INFINITE)
            exit_code = win32process.GetExitCodeProcess(handle)
        finally:
            win32api.CloseHandle(handle)
        if not report.exists():
            return {"ok": False, "message": f"설치 결과가 없습니다(종료 코드 {exit_code}). 설치 창을 닫았거나 정책으로 차단됐을 수 있습니다."}
        try:
            return json.loads(report.read_text(encoding="utf-8-sig"))
        except Exception:
            return {"ok": False, "message": "Windows OCR 설치 결과를 읽지 못했습니다."}

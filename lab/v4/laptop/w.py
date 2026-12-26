import sys
l=['@echo off','cd /d "%~dp0"','echo May se khong tu ngu trong luc chay. Nho cam sac va dung gap man hinh.',
 'powershell -NoProfile -Command "$k = Add-Type -PassThru -Name Pw -Namespace Awake -MemberDefinition \'[DllImport(\\"kernel32.dll\\")] public static extern uint SetThreadExecutionState(uint f);\'; if ($k::SetThreadExecutionState([uint32]2147483649) -eq 0) { Write-Host \'Khong giu thuc duoc, hay tat che do ngu trong Settings.\' }; cmd /c \'.\\chay_test.bat\'"','pause']
open(sys.argv[1],'w',newline='').write('\r\n'.join(l)+'\r\n')

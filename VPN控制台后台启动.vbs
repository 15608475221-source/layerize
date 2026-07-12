' 雷火VPN控制台 · 后台静默启动
' 双击此文件即可在后台启动，关闭终端窗口不影响服务
' 停止服务: 在任务管理器结束 pythonw.exe 进程 (命令行包含 vpn_console\serve_prod)

Set objShell = CreateObject("WScript.Shell")
objShell.CurrentDirectory = "C:\Users\dengqile\layerize"

' 用 pythonw 后台运行 (无控制台窗口)
objShell.Run "pythonw vpn_console\serve_prod.py", 0, False

' 提示
WScript.Sleep 2000
MsgBox "雷火VPN控制台已后台启动!" & vbCrLf & vbCrLf & _
       "本机访问: http://127.0.0.1:7862" & vbCrLf & _
       "手机访问: http://10.241.13.211:7862", vbInformation, "雷火VPN控制台"

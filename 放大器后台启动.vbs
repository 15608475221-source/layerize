Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\dengqile\layerize"
sh.Run """C:\Users\dengqile\AppData\Local\Programs\Python\Python312\pythonw.exe"" ""C:\Users\dengqile\layerize\upscaler\serve_prod.py""", 0, False

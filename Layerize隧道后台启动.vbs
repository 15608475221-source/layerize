Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\dengqile\layerize"
sh.Run """C:\Users\dengqile\layerize\cloudflared.exe"" tunnel --config ""C:\Users\dengqile\.cloudflared\layerize-config.yml"" --no-autoupdate run layerize", 0, False

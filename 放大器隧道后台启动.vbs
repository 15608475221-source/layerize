Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "C:\Users\dengqile\layerize"
sh.Run """C:\Users\dengqile\layerize\cloudflared.exe"" tunnel --config ""C:\Users\dengqile\.cloudflared\upscaler-config.yml"" --no-autoupdate run upscaler", 0, False

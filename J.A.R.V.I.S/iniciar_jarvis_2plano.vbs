Set WshShell = CreateObject("WScript.Shell")

' Diretório do projeto Jarvis (ajuste se mover a pasta)
WshShell.CurrentDirectory = "C:\Users\overp\Downloads\JarvisPackageWork"

' Inicia o Jarvis em 2º plano: só escuta, aguarda 2 palmas ou "Vamos Acordar"
' Janela oculta (0). Não espera o processo terminar (False).
WshShell.Run "py -m main --background --wait-trigger", 0, False

Set WshShell = Nothing

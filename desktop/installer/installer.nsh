; Archipel41 – personnalisation de l'installateur NSIS
!macro customUnInstall
  ; Les données de l'utilisateur (%APPDATA%\Archipel41) sont conservées par défaut.
  MessageBox MB_YESNO|MB_ICONQUESTION "Souhaitez-vous également supprimer vos données Archipel41 (base locale, documents, sauvegardes) ?$\r$\n$\r$\nRépondez « Non » pour les conserver (recommandé si vous réinstallez)." /SD IDNO IDNO keep
    RMDir /r "$APPDATA\Archipel41"
  keep:
!macroend

; 1.7 — ancienne version au programme de désinstallation absent ou en erreur (fichier supprimé par un antivirus,
; installation interrompue…) : l'installation se poursuit par-dessus au lieu de s'arrêter. Les données de l'utilisateur
; (%APPDATA%\Archipel41) ne sont jamais concernées.
!macro customUnInstallCheck
  ${If} ${Errors}
    DetailPrint "Ancienne version : programme de désinstallation introuvable ; installation poursuivie (données conservées)."
    ClearErrors
  ${ElseIf} $R0 != 0
    DetailPrint "Ancienne version : désinstallation incomplète (code $R0) ; installation poursuivie par-dessus (données conservées)."
  ${EndIf}
!macroend

!macro customUnInstallCheckCurrentUser
  !insertmacro customUnInstallCheck
!macroend

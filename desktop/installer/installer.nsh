; Archipel41 – personnalisation de l'installateur NSIS
; Audit d'accès (16/12/2026) : outil de réinitialisation du mot de passe accessible depuis le menu Démarrer
; (auparavant seulement dans le dossier d'installation). Il agit sur la base locale du poste ; Archipel41 doit être fermé.
!macro customInstall
  CreateShortCut "$SMPROGRAMS\Archipel41 - Réinitialiser un mot de passe.lnk" "$INSTDIR\resources\backend\scripts\install\reinitialiser_mot_de_passe.bat" "" "$INSTDIR\Archipel41.exe" 0
!macroend

!macro customUnInstall
  Delete "$SMPROGRAMS\Archipel41 - Réinitialiser un mot de passe.lnk"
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

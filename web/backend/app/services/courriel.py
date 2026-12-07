"""1.10 — courriels déposés (.eml) : le message original est conservé tel quel, chaque pièce jointe devient un document lié.

Lecture avec la bibliothèque standard (module email, politique par défaut) : aucune dépendance ajoutée.
Les .msg (format Outlook) restent conservés tels quels : leur lecture demanderait une bibliothèque tierce, soumise à
l'accord de l'agence (licence, maintenance, vulnérabilités) avant toute installation.

Règles :
- chaque pièce jointe passe par les contrôles d'un dépôt normal (extension, taille, contenu, nom nettoyé) ; une pièce
  refusée n'empêche ni l'enregistrement du courriel ni celui des autres pièces ; chaque refus est nommé ;
- courriels imbriqués (transférés en pièce jointe) : lus jusqu'à 3 niveaux ; au-delà, les pièces sont signalées non extraites ;
- archive ZIP jointe illisible ou démesurée : refusée, avec son nom ;
- images de signature (incluses dans le corps, < 50 Ko) : listées, importées seulement à la demande ;
- pièce identique (même empreinte) à une pièce du projet : pas de copie, doublon signalé, lien proposé ;
- échec de lecture : le courriel reste enregistré, l'erreur et sa cause sont rendues et conservées dans la fiche.
Les adresses électroniques ne sont jamais écrites dans le journal technique ni dans les traces du serveur."""
from __future__ import annotations

import email
import email.policy
import hashlib
import io
import mimetypes
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

from fastapi import HTTPException

PROFONDEUR_MAX = 3
SIGNATURE_MAX_OCTETS = 50 * 1024
ZIP_MAX_FICHIERS = 200
ZIP_MAX_MO = 500
ZIP_RATIO_MAX = 200  # taux de compression au-delà duquel une archive est tenue pour suspecte (« zip bomb »)


@dataclass
class Piece:
    nom: str
    data: bytes
    type_mime: str
    niveau: int
    signature: bool = False


@dataclass
class Courriel:
    objet: str | None = None
    expediteur: str | None = None
    date: datetime | None = None
    pieces: list[Piece] = field(default_factory=list)
    signatures: list[Piece] = field(default_factory=list)
    hors_profondeur: list[str] = field(default_factory=list)
    texte: str = ""
    erreur: str | None = None


def _nom(part, n: int) -> str:
    name = part.get_filename()
    if name:
        return str(name)
    ext = mimetypes.guess_extension(part.get_content_type() or "") or ".bin"
    return f"piece-jointe-{n}{'.jpg' if ext == '.jpe' else ext}"


def _expediteur(msg) -> str | None:
    raw = msg.get("From")
    if not raw:
        return None
    pairs = getaddresses([str(raw)])
    if not pairs:
        return None
    name, addr = pairs[0]
    return f"{name} <{addr}>" if name and addr else (name or addr or None)


def lire(data: bytes) -> Courriel:
    """Lit un .eml. Ne lève jamais : une erreur de lecture est rendue dans `erreur`, avec sa cause."""
    out = Courriel()
    try:
        msg = email.message_from_bytes(data, policy=email.policy.default)
        if not any(msg.get(h) for h in ("From", "Date", "Subject", "To", "Message-ID")):
            out.erreur = "le fichier n'a pas la structure d'un courriel (aucun en-tête From, To, Date, Subject ni Message-ID)"
            return out
        out.objet = str(msg.get("Subject") or "").strip() or None
        out.expediteur = _expediteur(msg)
        try:
            out.date = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
        except (TypeError, ValueError, IndexError):
            out.date = None
        compteur = [0]
        textes: list[str] = []

        def parcourir(m, niveau: int) -> None:
            for part in (m.iter_parts() if m.is_multipart() else [m]):
                ctype = part.get_content_type()
                if ctype == "message/rfc822":
                    inner = part.get_payload()
                    inner = inner[0] if isinstance(inner, list) and inner else inner
                    if niveau + 1 > PROFONDEUR_MAX:
                        out.hors_profondeur.append(str(inner.get("Subject") or "courriel sans objet") if hasattr(inner, "get") else "courriel")
                        continue
                    if hasattr(inner, "iter_parts"):
                        parcourir(inner, niveau + 1)
                    continue
                if part.is_multipart():
                    parcourir(part, niveau)
                    continue
                disp = part.get_content_disposition()
                if disp != "attachment" and not part.get_filename() and ctype in ("text/plain", "text/html"):
                    if ctype == "text/plain" and niveau == 1:
                        try:
                            textes.append(part.get_content())
                        except (LookupError, ValueError):
                            pass
                    continue  # corps du message
                payload = part.get_payload(decode=True) or b""
                compteur[0] += 1
                piece = Piece(_nom(part, compteur[0]), payload, ctype, niveau)
                inline = disp == "inline" or (disp is None and part.get("Content-ID"))
                if ctype.startswith("image/") and inline and len(payload) < SIGNATURE_MAX_OCTETS:
                    piece.signature = True
                    out.signatures.append(piece)
                else:
                    out.pieces.append(piece)

        parcourir(msg, 1)
        out.texte = "\n".join(t for t in textes if t)[:200_000]
    except Exception as exc:  # message endommagé : on rend la cause, le fichier original reste enregistré
        out.erreur = f"lecture impossible ({type(exc).__name__} : {str(exc)[:160]})"
    return out


def controle_archive(nom: str, data: bytes) -> None:
    """Archive ZIP jointe : refusée si illisible, trop volumineuse, trop fournie ou anormalement compressée."""
    if Path(nom).suffix.lower() != ".zip":
        return
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            total = sum(i.file_size for i in infos)
            comp = sum(i.compress_size for i in infos) or 1
            if len(infos) > ZIP_MAX_FICHIERS or total > ZIP_MAX_MO * 1024 * 1024 or total / comp > ZIP_RATIO_MAX:
                raise HTTPException(422, "archive suspecte (taille décompressée ou nombre de fichiers anormal)")
            bad = zf.testzip()
            if bad:
                raise HTTPException(422, f"archive endommagée (fichier « {bad} »)")
    except zipfile.BadZipFile:
        raise HTTPException(422, "archive ZIP illisible")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def description(c: Courriel) -> str:
    parts = []
    if c.expediteur:
        parts.append(f"De : {c.expediteur}")
    if c.date:
        parts.append(f"Date : {c.date.strftime('%d/%m/%Y %H:%M')}")
    parts.append(f"Objet : {c.objet or '(sans objet)'}")
    return " · ".join(parts)

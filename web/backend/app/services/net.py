"""Messages d'erreur réseau compréhensibles (jamais de nom d'exception technique affiché à l'utilisateur)."""
import httpx


def explain(exc: BaseException, service: str = "Le service") -> str:
    if isinstance(exc, (httpx.ProxyError, httpx.ConnectError, httpx.ConnectTimeout)):
        return f"{service} est injoignable : vérifiez la connexion internet (ou le pare-feu / proxy de l'agence), puis réessayez."
    if isinstance(exc, httpx.TimeoutException):
        return f"{service} n'a pas répondu à temps. Réessayez dans quelques instants."
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return f"{service} a refusé l'accès ({code}) : vérifiez l'adresse ou les droits d'accès."
        if code == 429:
            return f"{service} limite le nombre de requêtes (429). Réessayez dans quelques minutes."
        return f"{service} a répondu par une erreur ({code})."
    if isinstance(exc, httpx.HTTPError):
        return f"{service} est injoignable ou a renvoyé une réponse invalide."
    return f"{service} a renvoyé une réponse illisible."


# ------------------------------------------------------------------ requêtes sortantes vers une adresse saisie (audit 1.9)
def check_outbound_url(url: str, allow_private: bool = False) -> None:
    """Refuse qu'une adresse SAISIE par un utilisateur fasse interroger par le serveur une machine interne (SSRF).

    Toujours refusés : boucle locale (127.0.0.1, ::1, localhost), adresses de liaison locale (169.254.x.x, dont les
    métadonnées des hébergeurs cloud), adresses non spécifiées, multidiffusion, réservées. Réseau privé (10.x, 172.16-31.x,
    192.168.x, fc00::/7) : seulement si `allow_private` (un administrateur peut déclarer un serveur cartographique de
    l'intranet). Le nom est résolu ici ; s'il ne se résout pas, la requête échouera d'elle-même (aucune adresse visée).
    Limite connue : une résolution DNS différente entre ce contrôle et la requête (rebinding) n'est pas couverte."""
    import ipaddress
    import socket
    from urllib.parse import urlsplit

    from fastapi import HTTPException

    parts = urlsplit(url)
    host = (parts.hostname or "").strip(".").lower()
    if parts.scheme not in ("http", "https") or not host:
        raise HTTPException(422, "Adresse http(s) complète requise.")
    if parts.username or parts.password:
        raise HTTPException(422, "L'adresse ne doit pas contenir d'identifiant ni de mot de passe.")
    if host == "localhost" or host.endswith(".localhost"):
        raise HTTPException(422, "Adresse refusée : le serveur n'interroge pas sa propre machine.")
    try:
        infos = socket.getaddrinfo(host, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
        addrs = {ipaddress.ip_address(i[4][0].split("%")[0]) for i in infos}
    except (socket.gaierror, UnicodeError, ValueError):
        try:
            addrs = {ipaddress.ip_address(host)}
        except ValueError:
            return  # nom inconnu : la requête échouera (« injoignable »), aucune machine n'est atteinte
    for ip in addrs:
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            raise HTTPException(422, "Adresse refusée : adresse locale ou réservée (le serveur n'interroge pas ces adresses).")
        if ip.is_private and not allow_private:
            raise HTTPException(403, "Adresse du réseau interne : seul un administrateur peut ajouter un service de l'intranet.")


class BlockedAddress(httpx.RequestError):
    """Requête sortante refusée avant toute connexion (adresse locale, de liaison locale ou réservée)."""


def _guard_request(request: httpx.Request) -> None:
    from fastapi import HTTPException

    try:
        check_outbound_url(str(request.url), allow_private=True)
    except HTTPException as exc:
        raise BlockedAddress(str(exc.detail), request=request) from None


def guarded_client(**kwargs) -> httpx.Client:
    """Client httpx des services configurés par l'administrateur (météo, géocodeur, urbanisme) — audit de mission S08.

    Chaque requête (redirections comprises) passe par check_outbound_url(allow_private=True) : un serveur de l'intranet
    reste possible, la machine elle-même (boucle locale), les adresses de liaison locale (métadonnées cloud) et les
    adresses réservées sont refusées AVANT toute connexion ; un port fermé ou ouvert ne se distingue donc plus.
    Le fournisseur d'IA (souvent un serveur local, ex. Ollama) n'utilise pas ce client : exception voulue."""
    hooks = kwargs.pop("event_hooks", {}) or {}
    hooks = {**hooks, "request": [*hooks.get("request", []), _guard_request]}
    return httpx.Client(event_hooks=hooks, **kwargs)

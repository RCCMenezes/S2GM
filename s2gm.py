"""Ligação ao S2GM (Sentinel-2 Global Mosaic): conta, encomendas e descarga."""
import calendar
import math
import re
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin

import requests
import truststore

# O S2GM envia o certificado incompleto: valida-o pelo Windows, que o sabe completar
truststore.inject_into_ssl()

API = "https://s2gm.land.copernicus.eu/api/v1"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
PASTA = Path(__file__).resolve().parent.parent  # D:\ALL\copernicus_mosaic
CREDENCIAIS = PASTA / "credenciais.txt"
INTERVALO = 30  # segundos entre consultas do estado de um pedido
ESPERA = (30, 120)  # segundos: ligar, receber
PRONTO = ("Done", "Partially completed")
FALHOU = ("Error", "Deleted", "None")
ESTADOS = {
    "Pending": "Em espera", "Queued": "Em espera", "Scheduled": "Agendado", "Running": "A produzir",
    "Done": "Pronto", "Partially completed": "Pronto em parte", "Error": "Erro",
    "Deleted": "Apagado", "None": "Sem resultado",
}


class ErroS2GM(Exception):
    """Erro com mensagem para mostrar na página."""


# ---------- Conta ----------
def ler_conta():
    """Duas linhas (utilizador e palavra-passe) ou uma só: utilizador:palavra-passe."""
    if not CREDENCIAIS.exists():
        raise ErroS2GM(f"Não encontrei {CREDENCIAIS}. Cria-o com duas linhas: utilizador e palavra-passe.")
    linhas = [x.strip() for x in CREDENCIAIS.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
    if len(linhas) == 1:
        linhas = re.split(r"[:;,\s]+", linhas[0], maxsplit=1)
    nomes = (r"^(utilizador|usuario|usuário|username|user|login|email|palavra-passe|password|senha|pass|pwd)"
             r"\s*[:=]\s*")
    linhas = [re.sub(nomes, "", x, flags=re.I) for x in linhas]
    if len(linhas) != 2 or not all(linhas):
        raise ErroS2GM(f"{CREDENCIAIS} tem de ter duas linhas: utilizador e palavra-passe.")
    return tuple(x.encode("utf-8") for x in linhas)


def pedir(metodo, caminho, **opcoes):
    try:
        r = requests.request(metodo, API + caminho, auth=ler_conta(), timeout=ESPERA,
                             allow_redirects=False, **opcoes)
    except requests.RequestException as e:
        raise ErroS2GM(f"Não consegui ligar ao S2GM ({type(e).__name__}).") from e
    if r.status_code in (401, 403):
        raise ErroS2GM("O S2GM recusou a conta. Verifica o utilizador e a palavra-passe no credenciais.txt.")
    if r.status_code >= 400:
        try:
            texto = r.json().get("error") or r.text
        except (ValueError, AttributeError):
            texto = r.text
        if "already processed" in str(texto):
            raise ErroS2GM("Este pedido já foi feito antes. Descarrega-o na lista de pedidos.")
        raise ErroS2GM(f"O S2GM respondeu com erro {r.status_code}: {str(texto)[:300]}")
    return r


# ---------- Lugar, área e datas ----------
def procurar_lugar(texto):
    """Devolve [(nome, (oeste, sul, leste, norte)), ...] do OpenStreetMap."""
    try:
        r = requests.get(NOMINATIM, timeout=ESPERA, headers={"User-Agent": "app-mosaico-s2gm"},
                         params={"q": texto, "format": "jsonv2", "limit": 5, "accept-language": "pt"})
        r.raise_for_status()
        achados = r.json()
    except (requests.RequestException, ValueError) as e:
        raise ErroS2GM(f"Não consegui procurar o lugar ({type(e).__name__}).") from e
    lugares = {}
    for x in achados:
        sul, norte, oeste, leste = map(float, x["boundingbox"])
        lugares.setdefault(x["display_name"], (oeste, sul, leste, norte))
    return list(lugares.items())


def validar_area(oeste, sul, leste, norte):
    if any(v is None for v in (oeste, sul, leste, norte)):
        raise ErroS2GM("Procura um lugar ou preenche os quatro limites da área.")
    if not (-180 <= oeste < leste <= 180 and -90 <= sul < norte <= 90):
        raise ErroS2GM("Limites errados: oeste tem de ser menor que leste, e sul menor que norte.")
    if leste - oeste > 10 or norte - sul > 10:
        raise ErroS2GM("Área grande demais: o S2GM aceita no máximo 10 x 10 graus. Diminui os limites.")


def area_km2(oeste, sul, leste, norte):
    faixa = math.sin(math.radians(norte)) - math.sin(math.radians(sul))
    return 6371.0072 ** 2 * math.radians(leste - oeste) * faixa


def tipo_periodo(ini, fim):
    if fim < ini:
        raise ErroS2GM("A data final é anterior à data inicial.")
    if fim >= date.today():
        raise ErroS2GM("A data final tem de ser anterior a hoje.")

    def fim_mes(ano, mes):
        return date(ano, mes, calendar.monthrange(ano, mes)[1])

    if ini == fim:
        return "DAY"
    if ini.day == 1:
        if fim == fim_mes(ini.year, ini.month):
            return "MONTH"
        if ini.month in (1, 4, 7, 10) and fim == fim_mes(ini.year, ini.month + 2):
            return "QUARTER"
        if ini.month == 1 and fim == date(ini.year, 12, 31):
            return "YEAR"
    if (ini.day in (1, 11) and fim == ini + timedelta(days=9)) or (
            ini.day == 21 and fim == fim_mes(ini.year, ini.month)):
        return "TENDAYS"
    return "CUSTOM"


def nome_pedido(lugar, ini, fim):
    limpo = unicodedata.normalize("NFKD", lugar or "").encode("ascii", "ignore").decode()
    limpo = re.sub(r"[^A-Za-z0-9]+", "_", limpo).strip("_") or "mosaico"
    return f"{limpo}_{ini}_{fim}"


# ---------- Pedidos ----------
def encomendar(nome, limites, ini, fim, resolucao, formato):
    validar_area(*limites)
    oeste, sul, leste, norte = limites
    corpo = {
        "name": nome,
        "type": "rgb_mosaic",
        "configuration": {
            "aoi": {"type": "Polygon", "coordinates": [[
                [oeste, sul], [leste, sul], [leste, norte], [oeste, norte], [oeste, sul]]]},
            "srs": "WGS84", "do_nir": False,
            "date_from": str(ini), "date_to": str(fim),
            "temporal_resolution": tipo_periodo(ini, fim),
            "cloud_mask": ["LX"], "resolution": resolucao, "output_format": formato,
        },
    }
    return pedir("POST", "/orders", json=corpo).json()["value"]["id"]


def listar_pedidos():
    pedidos = pedir("GET", "/orders").json().get("value") or []
    return sorted(pedidos, key=lambda x: x.get("created_at") or "", reverse=True)


# ---------- Descarga ----------
def para_https(endereco):
    # O S2GM responde com endereços http://, que não aceitam ligações
    return re.sub(r"^http://", "https://", endereco)


def listar_ficheiros(endereco, caminho=""):
    r = requests.get(endereco, timeout=ESPERA)
    if r.status_code == 404:
        raise ErroS2GM("O S2GM já não tem os ficheiros deste pedido.")
    r.raise_for_status()
    ficheiros = []
    for x in r.json():
        nome = x["name"]
        if nome in ("", ".", "..") or re.search(r'[\\/:*?"<>|]', nome):
            raise ErroS2GM(f"Nome de ficheiro inesperado: {nome}")
        url = endereco + quote(nome, safe="")
        if x["type"] == "directory":
            ficheiros += listar_ficheiros(url + "/", f"{caminho}{nome}/")
        else:
            ficheiros.append((url, caminho + nome, int(x["size"])))
    return ficheiros


def descarregar(id_pedido, avisar=lambda feito, total: None):
    """Descarrega todos os ficheiros do pedido. Devolve a pasta onde ficaram."""
    r = pedir("GET", f"/orders/{id_pedido}/download")
    destino = r.headers.get("Location")
    if not destino:
        raise ErroS2GM("O S2GM não indicou onde está o mosaico.")
    destino = para_https(urljoin(r.url, destino)).rstrip("/") + "/"
    try:
        ficheiros = listar_ficheiros(destino)
        if not ficheiros:
            raise ErroS2GM("Este pedido não tem ficheiros.")
        total, feito = sum(f[2] for f in ficheiros), 0
        for url, local, tamanho in ficheiros:
            final = PASTA / local
            if final.exists():
                if final.stat().st_size != tamanho:
                    raise ErroS2GM(f"Já existe com outro tamanho, não foi substituído: {final}")
                feito += tamanho
                avisar(feito, total)
                continue
            final.parent.mkdir(parents=True, exist_ok=True)
            parcial = final.with_name(final.name + ".parcial")
            with requests.get(url, stream=True, timeout=ESPERA) as resposta:
                resposta.raise_for_status()
                with open(parcial, "wb") as f:
                    for bloco in resposta.iter_content(1 << 20):
                        f.write(bloco)
                        feito += len(bloco)
                        avisar(feito, total)
            if parcial.stat().st_size != tamanho:
                raise ErroS2GM(f"Descarga incompleta: {local}")
            parcial.replace(final)
    except (requests.RequestException, OSError, ValueError) as e:
        raise ErroS2GM(f"A descarga falhou ({type(e).__name__}). Tenta outra vez.") from e
    return PASTA / Path(ficheiros[0][1]).parts[0]


# ---------- Acompanhamento em segundo plano ----------
tarefas = {}  # id do pedido -> {"nome", "texto", "fase"}; fase: ativo, feito ou erro
_trinco = threading.Lock()


def acompanhar(id_pedido, nome):
    """Espera que o pedido fique pronto e descarrega-o, sem prender a página."""
    with _trinco:
        if tarefas.get(id_pedido, {}).get("fase") == "ativo":
            return
        tarefas[id_pedido] = {"nome": nome, "texto": "A consultar o S2GM…", "fase": "ativo"}
    threading.Thread(target=_trabalho, args=(id_pedido,), daemon=True).start()


def _trabalho(id_pedido):
    tarefa = tarefas[id_pedido]
    falhas = 0

    def avisar(feito, total):
        tarefa["texto"] = f"A descarregar: {inteiro(feito)} de {inteiro(total)} bytes"

    try:
        while True:
            try:
                estado = pedir("GET", f"/orders/{id_pedido}").json()["status"]
                falhas = 0
            except ErroS2GM:
                falhas += 1
                if falhas >= 5:
                    raise
                time.sleep(INTERVALO)
                continue
            if estado in PRONTO:
                break
            if estado in FALHOU:
                raise ErroS2GM(f"O S2GM não produziu o mosaico. Estado: {ESTADOS.get(estado, estado)}")
            tarefa["texto"] = f"{ESTADOS.get(estado, estado)} no S2GM (visto às {datetime.now():%H:%M:%S})"
            time.sleep(INTERVALO)
        pasta = descarregar(id_pedido, avisar)
        tarefa.update(texto=f"Descarregado em {pasta}", fase="feito")
    except ErroS2GM as e:
        tarefa.update(texto=str(e), fase="erro")
    except Exception as e:  # a página tem de mostrar qualquer falha, não ficar parada
        tarefa.update(texto=f"Erro inesperado: {type(e).__name__}: {e}", fase="erro")


# ---------- Formatos portugueses ----------
def inteiro(n):
    return f"{n:,}".replace(",", ".")


def decimal(n):
    parte, casas = f"{n!r}".split(".")
    return f"{inteiro(int(parte))},{casas}"


def data_pt(texto):
    return f"{date.fromisoformat(texto[:10]):%d/%m/%Y}" if texto else ""

#!/usr/bin/env python3
"""Alerta quando houver bilhetes para a final da Allianz Cup 2026/27.

Só observa e avisa: não compra, não inicia sessão e não contorna filas ou CAPTCHAs.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import smtplib
import sys
import unicodedata
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from email.message import EmailMessage
from enum import Enum
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

log = logging.getLogger("monitor")

DATA_FINAL = date(2027, 1, 9)
DATA_FINAL_CURTA = "09/01"
URL_BILHETEIRA = "https://bilhetes.ligaportugal.pt/en/tournament/allianz-cup/booking"
URL_CONTINENTE = "https://feed.continente.pt/liga-portugal"


class Estado(str, Enum):
    DISPONIVEL = "disponivel"
    ESGOTADO = "esgotado"
    AINDA_NAO = "ainda_nao"


@dataclass(frozen=True)
class Resultado:
    fonte: str
    estado: Estado
    url: str
    detalhe: str = ""


class PaginaInesperada(RuntimeError):
    """A página mudou ou não carregou: é diferente de 'ainda não há bilhetes'."""


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos e com espaços simples."""
    sem_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acentos).strip().lower()


# ---------------------------------------------------------------- classificação (sem browser)

def classificar_bilheteira(cartoes: list[dict]) -> Resultado:
    """Cada cartão é {'href', 'texto'}; a 1.ª linha do texto é a fase ('Semi-finals', 'Final')."""
    for cartao in cartoes:
        linhas = [normalizar(l) for l in cartao["texto"].splitlines() if l.strip()]
        # igualdade exata: 'Semi-finals' e 'Final Four' contêm 'final' mas não são a final
        if not linhas or linhas[0] != "final":
            continue
        texto = " ".join(linhas)
        if "sold out" in texto or "esgotado" in texto:
            estado = Estado.ESGOTADO
        elif "coming soon" in texto or "brevemente" in texto:
            estado = Estado.AINDA_NAO
        else:
            estado = Estado.DISPONIVEL
        return Resultado("Bilheteira Liga Portugal", estado,
                         urljoin(URL_BILHETEIRA, cartao["href"]), " | ".join(linhas))
    return Resultado("Bilheteira Liga Portugal", Estado.AINDA_NAO, URL_BILHETEIRA)


def classificar_continente(texto_calendario: str) -> Resultado:
    """Recebe o texto do calendário com a fase 'Final' já selecionada."""
    texto = normalizar(texto_calendario)

    def resultado(estado: Estado) -> Resultado:
        return Resultado("Continente", estado, URL_CONTINENTE, texto[-300:])

    if "aguarda sorteio" in texto:
        return resultado(Estado.AINDA_NAO)
    if DATA_FINAL_CURTA not in texto:
        raise PaginaInesperada("a fase 'Final' não mostra o jogo de 09/01 nem 'Aguarda sorteio'")
    if re.search(r"desde ?€|comprar", texto.split(DATA_FINAL_CURTA, 1)[1]):
        return resultado(Estado.DISPONIVEL)
    if "esgotado" in texto:
        return resultado(Estado.ESGOTADO)
    return resultado(Estado.AINDA_NAO)


# ---------------------------------------------------------------- browser

def ver_bilheteira(page) -> Resultado:
    page.goto(URL_BILHETEIRA, wait_until="domcontentloaded")
    page.get_by_role("heading", name=re.compile("choose your match", re.I)).wait_for()
    seletor = 'a[href*="/allianz-cup/booking/"]'
    try:
        page.locator(seletor).first.wait_for(timeout=10_000)
    except Exception:
        log.info("Bilheteira: sem jogos listados.")
    cartoes = page.eval_on_selector_all(
        seletor, "els => els.map(e => ({href: e.getAttribute('href'), texto: e.innerText}))"
    )
    return classificar_bilheteira(cartoes)


def recusar_cookies(page) -> None:
    try:
        page.get_by_role("button", name="Personalizar").click(timeout=8_000)
        page.get_by_role("button", name="Rejeitar todos").click(timeout=8_000)
    except Exception:
        log.info("Continente: sem aviso de cookies.")


def ver_continente(page) -> Resultado:
    page.goto(URL_CONTINENTE, wait_until="domcontentloaded")
    recusar_cookies(page)
    page.get_by_role("heading", name="Allianz Cup", exact=True).click()
    # a lista de fases é a que passa a mostrar 'Meias Finais' / 'Final'
    fases = page.get_by_role("combobox").filter(has=page.locator("input[readonly]")).first
    fases.click()
    page.get_by_role("option", name="Final", exact=True).click()
    page.wait_for_timeout(3_000)
    corpo = page.locator("body").inner_text()
    partes = re.split(r"calend[aá]rio liga portugal", corpo, flags=re.I)
    if len(partes) < 2:
        raise PaginaInesperada("não encontrei o calendário")
    calendario = re.split(r"compre bilhetes para assistir", partes[-1], flags=re.I)[0]
    return classificar_continente(calendario)


FONTES = {"bilheteira": ver_bilheteira, "continente": ver_continente}


def verificar() -> tuple[list[Resultado], list[str]]:
    from playwright.sync_api import sync_playwright

    resultados, falhas = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for nome, ver in FONTES.items():
            contexto = browser.new_context(locale="pt-PT", timezone_id="Europe/Lisbon")
            page = contexto.new_page()
            page.set_default_timeout(30_000)
            try:
                resultados.append(ver(page))
            except Exception as erro:  # uma fonte com problemas não impede a outra
                log.error("%s falhou: %s", nome, erro)
                falhas.append(nome)
                try:
                    page.screenshot(path=f"erro-{nome}.png", full_page=True)
                except Exception:
                    log.warning("Sem captura de ecrã de %s.", nome)
            finally:
                contexto.close()
        browser.close()
    return resultados, falhas


# ---------------------------------------------------------------- alertas

def pedido(url: str, dados: dict | None = None, cabecalhos: dict | None = None):
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(url, data=corpo, headers=cabecalhos or {})
    with urllib.request.urlopen(req, timeout=20) as resposta:
        return json.load(resposta)


def avisar_ntfy(topico: str, titulo: str, mensagem: str, url: str) -> None:
    pedido("https://ntfy.sh/", {
        "topic": topico, "title": titulo, "message": mensagem,
        "click": url, "priority": 5, "tags": ["soccer"],
    }, {"Content-Type": "application/json"})


def avisar_email(destino: str, titulo: str, mensagem: str) -> None:
    """Envia pelo Gmail. SMTP_PASS é uma 'palavra-passe de aplicação', não a da conta."""
    utilizador = os.getenv("SMTP_USER") or destino
    email = EmailMessage()
    email["Subject"], email["From"], email["To"] = titulo, utilizador, destino
    email.set_content(mensagem)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as servidor:
        servidor.login(utilizador, os.environ["SMTP_PASS"].replace(" ", ""))
        servidor.send_message(email)


class Github:
    """Cria uma issue (o GitHub envia email). A própria issue evita alertas repetidos."""

    def __init__(self, repo: str, token: str, dono: str):
        self.base = f"https://api.github.com/repos/{repo}/issues"
        self.dono = dono
        self.cabecalhos = {"Authorization": f"Bearer {token}",
                           "Accept": "application/vnd.github+json"}

    def ja_avisado(self, titulo: str) -> bool:
        issues = pedido(f"{self.base}?state=all&per_page=100", cabecalhos=self.cabecalhos)
        return any(i["title"] == titulo for i in issues)

    def criar(self, titulo: str, corpo: str) -> None:
        pedido(self.base, {"title": titulo, "body": corpo, "assignees": [self.dono]},
               self.cabecalhos)


def alertar(resultado: Resultado) -> None:
    titulo = f"Bilhetes da final Allianz Cup: {resultado.fonte}"
    mensagem = f"Há bilhetes à venda. Comprar: {resultado.url}"
    topico = os.getenv("NTFY_TOPIC")
    github = None
    if os.getenv("GITHUB_TOKEN") and os.getenv("GITHUB_REPOSITORY"):
        github = Github(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"],
                        os.getenv("GITHUB_REPOSITORY_OWNER", ""))
        if github.ja_avisado(titulo):
            log.info("Já tinha avisado: %s", titulo)
            return
    canais = []
    if os.getenv("EMAIL_TO"):
        canais.append(("email", lambda: avisar_email(os.environ["EMAIL_TO"], titulo, mensagem)))
    if topico:
        canais.append(("ntfy", lambda: avisar_ntfy(topico, titulo, mensagem, resultado.url)))
    if not canais and not github:
        print(f"{titulo}\n{mensagem}")
        return
    falhados = []
    for nome, enviar in canais:
        try:
            enviar()
            log.info("Alerta enviado por %s.", nome)
        except Exception as erro:
            log.error("%s falhou: %s", nome, erro)
            falhados.append(nome)
    # a issue marca o alerta como entregue: só se cria se nada falhou, para haver nova tentativa
    if falhados:
        raise RuntimeError(f"falhou o alerta por: {', '.join(falhados)}")
    if github:
        github.criar(titulo, f"{mensagem}\n\n```\n{resultado.detalhe}\n```")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--testar-alerta", action="store_true", help="envia um alerta de teste")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.testar_alerta:
        marca = datetime.now(ZoneInfo("Europe/Lisbon")).strftime("%d/%m %H:%M")
        alertar(Resultado(f"TESTE {marca}", Estado.DISPONIVEL, URL_BILHETEIRA, "teste"))
        return 0

    if datetime.now(ZoneInfo("Europe/Lisbon")).date() > DATA_FINAL:
        log.info("A final já passou. Nada a fazer.")
        return 0

    resultados, falhas = verificar()
    for r in resultados:
        log.info("%s: %s", r.fonte, r.estado.value)
        if r.estado is Estado.DISPONIVEL:
            alertar(r)
    # saída 1 = o GitHub avisa que a execução falhou (um monitor cego não pode parecer saudável)
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())

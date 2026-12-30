import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from monitor import (Estado, PaginaInesperada, classificar_bilheteira,  # noqa: E402
                     classificar_continente)

SEMI = {"href": "/en/tournament/allianz-cup/booking/allianz-cup-sf1",
        "texto": "Semi-finals\nFC Porto\nVS\nSL Benfica\nTue 5 Jan, 20:15"}


def final(extra=""):
    return {"href": "/en/tournament/allianz-cup/booking/allianz-cup-final",
            "texto": f"Final\nA\nVS\nB\nSat 9 Jan, 20:15\n{extra}"}


class Bilheteira(unittest.TestCase):
    def test_meias_finais_nao_disparam(self):
        self.assertIs(classificar_bilheteira([SEMI]).estado, Estado.AINDA_NAO)

    def test_final_a_venda(self):
        r = classificar_bilheteira([SEMI, final()])
        self.assertIs(r.estado, Estado.DISPONIVEL)
        self.assertTrue(r.url.endswith("/allianz-cup-final"))

    def test_final_esgotada(self):
        self.assertIs(classificar_bilheteira([final("Sold out")]).estado, Estado.ESGOTADO)


class Continente(unittest.TestCase):
    def test_aguarda_sorteio(self):
        self.assertIs(classificar_continente("Final\nAguarda sorteio").estado, Estado.AINDA_NAO)

    def test_a_venda(self):
        texto = "Final\nSábado\n09/01 | 20h15\nLeiria\nDesde € 16,00"
        self.assertIs(classificar_continente(texto).estado, Estado.DISPONIVEL)

    def test_esgotado(self):
        texto = "Final\n09/01 | 20h15\nLeiria\nESGOTADO"
        self.assertIs(classificar_continente(texto).estado, Estado.ESGOTADO)

    def test_nao_vende(self):
        texto = "09/01 | 20h15\nO Continente não vende bilhetes para este jogo."
        self.assertIs(classificar_continente(texto).estado, Estado.AINDA_NAO)

    def test_meias_finais_sao_pagina_inesperada(self):
        with self.assertRaises(PaginaInesperada):
            classificar_continente("Meias Finais\n06/01 | 20h15\nDesde € 16,00")


if __name__ == "__main__":
    unittest.main()

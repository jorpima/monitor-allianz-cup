# Alerta de bilhetes: final da Allianz Cup 2026/27

Avisa quando houver bilhetes (ou vouchers) para a final de 9 de janeiro de 2027, em Leiria.
Só observa e avisa: não compra nem inicia sessão.

| Fonte | O que conta como disponível |
|---|---|
| Bilheteira oficial da Liga | existe um cartão «Final» sem «Sold out» |
| Continente Feed | Allianz Cup → fase «Final» mostra o jogo de 09/01 com preço |

## Instalar no GitHub

1. Criar um repositório e enviar estes ficheiros (incluindo a pasta `.github`).
2. Opcional, para notificação no telemóvel: instalar a app **ntfy**, subscrever um tópico
   difícil de adivinhar e guardar o nome em *Settings → Secrets and variables → Actions*
   como `NTFY_TOPIC`.
   Para receber email, criar também os secrets `EMAIL_TO` (destinatário) e `SMTP_PASS`
   (palavra-passe de aplicação do Gmail dessa conta).
3. Em *Actions → Bilhetes Allianz Cup → Run workflow*, correr uma vez com «alerta de teste»
   e outra sem, para confirmar que as duas páginas são lidas.

Quando há bilhetes é criada uma issue (o GitHub envia email) e, se configurado, um aviso ntfy.
Se uma página mudar ou bloquear, a execução fica vermelha e guarda uma captura de ecrã.

## Correr no computador

    pip install -r requirements.txt
    playwright install chromium
    python monitor.py

## Testes

    python -m unittest discover -s tests

## Limitações

- Verifica de 15 em 15 minutos, mas o GitHub pode atrasar ou saltar execuções agendadas.
- Os agendamentos só correm no ramo principal.
- Se os sites mudarem de estrutura, os seletores têm de ser atualizados.

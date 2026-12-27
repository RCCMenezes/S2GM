"""Página para encomendar e descarregar mosaicos do S2GM. Abrir em http://127.0.0.1:8013"""
import socket
import sys
import threading
import webbrowser
from datetime import date, timedelta

import dash_leaflet as dl
from dash import ALL, Dash, Input, Output, State, ctx, dcc, html, no_update

import s2gm

PORTA = 8013

app = Dash(__name__, title="Mosaicos S2GM", update_title=None)
server = app.server


def campo(rotulo, *filhos):
    return html.Div([html.Label(rotulo), *filhos], className="campo")


def limite(nome, rotulo):
    return campo(rotulo, dcc.Input(id=nome, type="number", step="any", className="entrada"))


def escolher_data(nome, valor):
    return dcc.DatePickerSingle(id=nome, date=valor, display_format="DD/MM/YYYY", first_day_of_week=1,
                                min_date_allowed="2015-07-01",
                                max_date_allowed=str(date.today() - timedelta(days=1)))


def pagina():
    fim = date.today().replace(day=1) - timedelta(days=1)  # último mês completo
    return html.Div([
        html.H1("Mosaicos Sentinel-2 (S2GM)"),
        html.P("Escolhe o lugar e as datas. A aplicação encomenda, espera e descarrega."),
        html.Div([
            html.Div([
                html.H2("Novo pedido"),
                campo("Lugar", html.Div([
                    dcc.Input(id="lugar", type="text", placeholder="Lisboa, Portugal", className="entrada"),
                    html.Button("Procurar", id="procurar", className="secundario")], className="linha")),
                campo("Resultado da procura", dcc.Dropdown(id="achados", placeholder="Procura um lugar primeiro",
                                                           clearable=False)),
                html.Div([limite("oeste", "Oeste"), limite("sul", "Sul"),
                          limite("leste", "Leste"), limite("norte", "Norte")], className="quatro"),
                html.Div([campo("Data inicial", escolher_data("ini", str(fim.replace(day=1)))),
                          campo("Data final", escolher_data("fim", str(fim)))], className="dois"),
                html.Div([
                    campo("Resolução", dcc.Dropdown(
                        id="resolucao", value="10", clearable=False, searchable=False,
                        options=[{"label": f"{r} metros", "value": r} for r in ("10", "20", "60")])),
                    campo("Formato", dcc.Dropdown(
                        id="formato", value="geotiff", clearable=False, searchable=False,
                        options=[{"label": n, "value": v} for n, v in (
                            ("GeoTIFF", "geotiff"), ("JPEG 2000", "jpeg2000"), ("NetCDF", "netcdf"),
                            ("COG", "COG"))]))], className="dois"),
                html.Button("Encomendar e descarregar", id="encomendar", className="principal"),
                html.Div(id="aviso", className="aviso", role="status"),
            ], className="cartao"),
            html.Div([
                dl.Map([dl.TileLayer(attribution="© OpenStreetMap"), dl.LayerGroup(id="retangulo")], id="mapa",
                       center=[20, 0], zoom=2, className="mapa"),
                html.Div(id="area", className="nota"),
            ], className="cartao"),
        ], className="colunas"),
        html.Div([html.H2("Em curso"), html.Div(id="em-curso")], className="cartao"),
        html.Div([
            html.Div([html.H2("Os meus pedidos"),
                      html.Button("Atualizar", id="atualizar", className="secundario")], className="titulo"),
            dcc.Loading(html.Div(id="pedidos")),
        ], className="cartao"),
        dcc.ConfirmDialog(id="confirmar"),
        dcc.Store(id="preparado"),
        dcc.Store(id="mudou", data=0),
        dcc.Store(id="terminadas", data=0),
        dcc.Interval(id="relogio", interval=3000),
    ], className="pagina")


app.layout = pagina


@app.callback(Output("achados", "options"), Output("achados", "value"),
              Output("aviso", "children", allow_duplicate=True),
              Input("procurar", "n_clicks"), Input("lugar", "n_submit"), State("lugar", "value"),
              prevent_initial_call=True)
def procurar(_, __, texto):
    if not (texto or "").strip():
        return no_update, no_update, "Escreve o nome de um lugar."
    try:
        achados = s2gm.procurar_lugar(texto.strip())
    except s2gm.ErroS2GM as e:
        return no_update, no_update, str(e)
    if not achados:
        return [], None, f"Lugar não encontrado: {texto}"
    opcoes = [{"label": nome, "value": ";".join(map(repr, caixa))} for nome, caixa in achados]
    return opcoes, opcoes[0]["value"], ""


@app.callback(Output("oeste", "value"), Output("sul", "value"), Output("leste", "value"),
              Output("norte", "value"), Input("achados", "value"), prevent_initial_call=True)
def preencher(valor):
    return [float(x) for x in valor.split(";")] if valor else [None] * 4


@app.callback(Output("retangulo", "children"), Output("mapa", "viewport"), Output("area", "children"),
              Input("oeste", "value"), Input("sul", "value"), Input("leste", "value"), Input("norte", "value"))
def desenhar(*limites):
    if any(v is None for v in limites):
        return [], no_update, "A área aparece aqui depois de escolheres o lugar."
    oeste, sul, leste, norte = limites
    if not (-180 <= oeste < leste <= 180 and -90 <= sul < norte <= 90):
        return [], no_update, "Limites errados: oeste tem de ser menor que leste, e sul menor que norte."
    caixa = [[sul, oeste], [norte, leste]]
    texto = f"Área: {s2gm.decimal(s2gm.area_km2(*limites))} km²"
    try:
        s2gm.validar_area(*limites)
    except s2gm.ErroS2GM as e:
        texto += f". {e}"
    return dl.Rectangle(bounds=caixa, color="#1f6f54"), {"bounds": caixa, "transition": "fitBounds"}, texto


@app.callback(Output("confirmar", "displayed"), Output("confirmar", "message"), Output("preparado", "data"),
              Output("aviso", "children", allow_duplicate=True),
              Input("encomendar", "n_clicks"),
              State("lugar", "value"), State("oeste", "value"), State("sul", "value"), State("leste", "value"),
              State("norte", "value"), State("ini", "date"), State("fim", "date"),
              State("resolucao", "value"), State("formato", "value"), prevent_initial_call=True)
def preparar(_, lugar, oeste, sul, leste, norte, ini, fim, resolucao, formato):
    limites = [oeste, sul, leste, norte]
    try:
        s2gm.validar_area(*limites)
        if not ini or not fim:
            raise s2gm.ErroS2GM("Escolhe as duas datas.")
        ini, fim = date.fromisoformat(ini[:10]), date.fromisoformat(fim[:10])
        s2gm.tipo_periodo(ini, fim)
    except s2gm.ErroS2GM as e:
        return False, "", no_update, str(e)
    dados = {"nome": s2gm.nome_pedido(lugar, ini, fim), "limites": limites, "ini": str(ini), "fim": str(fim),
             "resolucao": resolucao, "formato": formato}
    mensagem = (f"Enviar este pedido ao S2GM?\n\n{dados['nome']}\nImagens de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}\n"
                f"Área: {s2gm.decimal(s2gm.area_km2(*limites))} km²\n\nConta para a tua quota.")
    return True, mensagem, dados, ""


@app.callback(Output("aviso", "children"), Output("mudou", "data"),
              Input("confirmar", "submit_n_clicks"), State("preparado", "data"), State("mudou", "data"),
              prevent_initial_call=True)
def enviar(_, d, mudou):
    try:
        id_pedido = s2gm.encomendar(d["nome"], d["limites"], date.fromisoformat(d["ini"]),
                                    date.fromisoformat(d["fim"]), d["resolucao"], d["formato"])
    except s2gm.ErroS2GM as e:
        return str(e), no_update
    s2gm.acompanhar(id_pedido, d["nome"])
    return "Pedido enviado. Podes acompanhar em «Em curso».", mudou + 1


@app.callback(Output("em-curso", "children"), Output("terminadas", "data"), Input("relogio", "n_intervals"), Input("mudou", "data"),
              Input({"tipo": "descarregar", "id": ALL, "nome": ALL}, "n_clicks"),
              State("terminadas", "data"))
def em_curso(_, __, cliques, antes):
    if isinstance(ctx.triggered_id, dict) and any(cliques) and ctx.triggered[0]["value"]:
        s2gm.acompanhar(ctx.triggered_id["id"], ctx.triggered_id["nome"])
    if not s2gm.tarefas:
        return html.P("Nada em curso.", className="nota"), no_update
    terminadas = sum(t["fase"] != "ativo" for t in s2gm.tarefas.values())
    linhas = [html.Div([html.Strong(t["nome"]), html.Span(t["texto"])], className=f"tarefa {t['fase']}")
              for t in reversed(list(s2gm.tarefas.values()))]
    return linhas, terminadas if terminadas != antes else no_update  # ao mudar, atualiza a lista de pedidos


@app.callback(Output("pedidos", "children"), Input("atualizar", "n_clicks"), Input("mudou", "data"),
              Input("terminadas", "data"))
def pedidos(*_):
    try:
        lista = s2gm.listar_pedidos()
    except s2gm.ErroS2GM as e:
        return html.P(str(e), className="aviso")
    if not lista:
        return html.P("Ainda não tens pedidos no S2GM.", className="nota")
    linhas = []
    for p in lista:
        c = p.get("configuration") or {}
        imagens = (f"{s2gm.data_pt(c['date_from'])} a {s2gm.data_pt(c['date_to'])}"
                   if c.get("date_from") and c.get("date_to") else "")
        botao = html.Button("Descarregar", id={"tipo": "descarregar", "id": p["id"], "nome": p["name"]},
                            className="secundario", disabled=p.get("status") not in s2gm.PRONTO)
        linhas.append(html.Tr([html.Td(s2gm.data_pt(p.get("created_at"))), html.Td(p["name"]), html.Td(imagens),
                               html.Td(s2gm.ESTADOS.get(p.get("status"), p.get("status"))), html.Td(botao)]))
    cabecalho = html.Tr([html.Th(x) for x in ("Pedido em", "Nome", "Imagens de", "Estado", "")])
    return html.Div(html.Table([html.Thead(cabecalho), html.Tbody(linhas)]), className="tabela")


def ja_aberta():
    with socket.socket() as s:
        s.settimeout(2)
        return s.connect_ex(("127.0.0.1", PORTA)) == 0


if __name__ == "__main__":
    # O Windows deixa abrir várias cópias na mesma porta, e a página podia usar uma antiga
    if ja_aberta():
        print("\nA aplicação já está aberta noutra janela preta.\n"
              f"Usa a página http://127.0.0.1:{PORTA} ou fecha essa janela antes de abrir de novo.\n")
        sys.exit(1)
    print("\nMosaicos S2GM: deixa esta janela aberta enquanto usas a página. Para sair, fecha-a.\n")
    threading.Timer(2, webbrowser.open, [f"http://127.0.0.1:{PORTA}"]).start()
    app.run(host="127.0.0.1", port=PORTA, debug=False)

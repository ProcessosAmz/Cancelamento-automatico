"""Aba de consulta de atendimentos e ordens de serviço históricos."""
from datetime import date
import unicodedata

import pandas as pd
import streamlit as st

import hubsoft as h
import regularizacao as reg


def _norm(value):
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()


def _is_open(value):
    return any(s in _norm(value) for s in ("aberto", "pendente", "aguardando", "andamento"))


def _is_closed(value):
    return any(s in _norm(value) for s in ("fechado", "concluido", "finalizado", "cancelado"))


def _get(row, *names):
    for name in names:
        val = row.get(name) if isinstance(row, dict) else None
        if val not in (None, ""):
            return val
    return ""


def _rel(row, *names):
    val = _get(row, *names)
    return val if isinstance(val, dict) else {}


def _display_rel(value, *names):
    if isinstance(value, dict):
        return _get(value, *names)
    if isinstance(value, list):
        return ", ".join(str(_display_rel(item, *names)) for item in value if item)
    return value or ""


def _os_rows(filtered):
    rows = []
    for _, at in filtered.iterrows():
        for item in at["OS detalhe"]:
            tipo = _get(item, "tipo_ordem_servico")
            tecnico = _get(item, "tecnicos", "tecnico_responsavel", "usuario_responsavel")
            rows.append({
                "OS": _get(item, "numero_ordem_servico", "id_ordem_servico"),
                "Tipo de OS": _display_rel(tipo, "descricao", "nome"),
                "Data de abertura": _get(item, "data_cadastro", "data_abertura"),
                "Data de conclusão": _get(item, "data_termino_executado", "data_conclusao"),
                "Status da OS": _get(item, "status", "status_fechamento"),
                "Motivo/descrição de fechamento": _get(item, "descricao_fechamento"),
                "Técnico responsável": _display_rel(tecnico, "nome", "nome_usuario", "descricao"),
                "Atendimento vinculado": at["Atendimento"],
                "Cliente": at["Cliente"],
            })
    return pd.DataFrame(rows, columns=[
        "OS", "Tipo de OS", "Data de abertura", "Data de conclusão", "Status da OS",
        "Motivo/descrição de fechamento", "Técnico responsável", "Atendimento vinculado", "Cliente",
    ])


def _flatten(atendimentos, ordens):
    os_por_at = {}
    for os_item in ordens:
        at_id = _get(os_item, "id_atendimento")
        if at_id != "":
            os_por_at.setdefault(str(at_id), []).append(os_item)
    rows = []
    for at in atendimentos:
        aid = _get(at, "id_atendimento", "protocolo")
        cliente = _rel(at, "cliente")
        tipo = _rel(at, "tipo_atendimento")
        status = _rel(at, "atendimento_status", "status_atendimento")
        fila = _rel(at, "fila")
        responsavel = _rel(at, "usuario_responsavel", "responsavel")
        linked = os_por_at.get(str(aid), [])
        if not linked:
            linked = [o for o in ordens if str(_get(o, "id_atendimento")) == str(aid)]
        dt = _get(at, "data_cadastro", "data_abertura", "created_at")
        os_status = ", ".join(sorted({str(_get(o, "status", "status_fechamento")) for o in linked if _get(o, "status", "status_fechamento")}))
        rows.append({
            "Atendimento": aid,
            "Cliente": _get(cliente, "nome_razaosocial", "nome", "razao_social") or _get(at, "nome_cliente"),
            "Código": _get(cliente, "codigo_cliente") or _get(at, "codigo_cliente"),
            "Data de abertura": dt,
            "Tipo": _get(tipo, "descricao", "nome") or _get(at, "tipo_atendimento", "descricao"),
            "Status": _get(status, "descricao", "nome", "status") or _get(at, "status", "descricao_status"),
            "Fila": _get(fila, "descricao", "nome") or _get(at, "fila_atual"),
            "Responsável": _get(responsavel, "nome", "nome_usuario", "email") or _get(at, "responsavel"),
            "OS vinculadas": len(linked),
            "Status OS": os_status,
            "Detalhe": at,
            "OS detalhe": linked,
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["_data"] = pd.to_datetime(df["Data de abertura"], errors="coerce", dayfirst=True)
        df["Tempo em aberto (dias)"] = (pd.Timestamp.now().normalize() - df["_data"].dt.normalize()).dt.days
    return df


def render(empresa, nome_empresa):
    st.title("Regularização de Atendimentos Antigos")
    st.caption(f"Consulta da instância {nome_empresa}. A data usada é a abertura do atendimento.")
    st.info("Modo Consulta ativo. A listagem não altera dados no HubSoft.")
    st.warning("O projeto não documenta uma operação suportada para encerrar atendimento ou OS, nem os motivos válidos. A regularização está bloqueada até esses dados serem confirmados; nenhuma rota de cancelamento de serviço será usada para isso.")
    st.caption("Regra operacional: se um atendimento tiver OS aberta, a OS deve ser tratada primeiro. Após cada OS, atualize a consulta: o sistema pode fechar o atendimento automaticamente. Só então verifique se o atendimento continua aberto.")

    mode = st.radio("Modo de operação", ["Consulta", "Regularização (indisponível)"], horizontal=True, key=f"reg_mode_{empresa}")
    if mode != "Consulta":
        st.error("Ações de encerramento indisponíveis: endpoint, transições de status e motivos não estão documentados no projeto.")

    with st.expander("Mapeamento da API utilizado", expanded=False):
        st.markdown("- `POST /graphql/v1` com o token OAuth já configurado em `hubsoft.py`.")
        st.markdown("- Atendimentos: `POST /api/v1/atendimento/consultar/paginado/50?page=N`, com o payload de data/status compartilhado.")
        st.markdown("- OS abertas: `POST /api/v1/ordem_servico/consultar/paginado/10?page=N`, com o payload de filtros compartilhado e status `pendente`, `aguardando_agendamento` e `aguardando_aprovacao`.")
        st.markdown("- REST `GET /api/v1/integracao/atendimento` e `GET /api/v1/integracao/ordem_servico` constam no inventário como desabilitados; as rotas de consulta paginada acima são as rotas observadas no painel.")
        st.markdown("- O inventário conhece `atendimentoById`, `ordemServicoById` e `ordemServicoByNumero`, mas não registra mutation/endpoint de fechamento.")

    query_start_col, query_end_col = st.columns(2)
    query_start = query_start_col.date_input("Data inicial", value=date(2015, 1, 1), key=f"reg_ini_{empresa}")
    query_end = query_end_col.date_input("Data final", value=date(2024, 12, 31), key=f"reg_fim_{empresa}")
    st.caption("O período filtra atendimentos pela abertura; na rota de OS informada, o mesmo período filtra data_inicio_programado.")
    if st.button("Consultar atendimentos", type="primary", key=f"reg_consultar_{empresa}"):
        progress = st.progress(0, text="Consultando páginas de atendimentos e OS…")
        try:
            atendimentos, ordens = reg.consultar_atendimentos_e_os(
                h.load_keys(empresa), query_start.isoformat(), query_end.isoformat(), progress.progress
            )
            st.session_state[f"reg_data_v2_{empresa}"] = _flatten(atendimentos, ordens)
            st.session_state[f"reg_err_v2_{empresa}"] = None
            progress.progress(1, text=f"Consulta concluída: {len(atendimentos)} atendimentos e {len(ordens)} OS.")
        except Exception as exc:
            st.session_state[f"reg_err_v2_{empresa}"] = str(exc)
            progress.empty()
    err = st.session_state.get(f"reg_err_v2_{empresa}")
    if err:
        st.error(f"Falha na consulta: {err}")
    df = st.session_state.get(f"reg_data_v2_{empresa}")
    if df is None:
        st.caption("Clique em Consultar atendimentos para mapear todos os registros via API.")
        return
    if df.empty:
        st.info("A API não retornou atendimentos.")
        return

    st.subheader("Filtros")
    c1, c2, c3 = st.columns(3)
    start = query_start
    end = query_end
    customer_code = c3.text_input("Código do cliente", key=f"reg_cod_{empresa}")
    c4, c5, c6 = st.columns(3)
    at_number = c4.text_input("Número/ID do atendimento", key=f"reg_num_{empresa}")
    os_number = c5.text_input("Número da OS", key=f"reg_os_{empresa}")
    type_options = sorted(x for x in df["Tipo"].dropna().astype(str).unique() if x)
    type_filter = c6.selectbox("Tipo de atendimento", ["Todos"] + type_options, key=f"reg_tipo_{empresa}")
    c7, c8, c9 = st.columns(3)
    status_options = sorted(x for x in df["Status"].dropna().astype(str).unique() if x)
    default_statuses = [x for x in status_options if any(t in _norm(x) for t in ("aberto", "pendente"))]
    status_filter = c7.multiselect("Status do atendimento", status_options, default=default_statuses, key=f"reg_status_{empresa}")
    queue_filter = c8.text_input("Fila", key=f"reg_fila_{empresa}")
    owner_filter = c9.text_input("Responsável", key=f"reg_resp_{empresa}")
    os_filter = st.text_input("Status da OS", key=f"reg_statusos_{empresa}")

    filtered = df.copy()
    filtered = filtered[(filtered["_data"].dt.date >= start) & (filtered["_data"].dt.date <= end)]
    if customer_code:
        filtered = filtered[filtered["Código"].astype(str).str.contains(customer_code, case=False, na=False)]
    if at_number:
        filtered = filtered[filtered["Atendimento"].astype(str).str.contains(at_number, case=False, na=False)]
    if os_number:
        filtered = filtered[filtered["OS detalhe"].apply(lambda xs: any(os_number in str(_get(o, "numero_ordem_servico", "id_ordem_servico")) for o in xs))]
    if type_filter != "Todos":
        filtered = filtered[filtered["Tipo"].astype(str) == type_filter]
    if status_filter:
        filtered = filtered[filtered["Status"].astype(str).isin(status_filter)]
    if queue_filter:
        filtered = filtered[filtered["Fila"].astype(str).str.contains(queue_filter, case=False, na=False)]
    if owner_filter:
        filtered = filtered[filtered["Responsável"].astype(str).str.contains(owner_filter, case=False, na=False)]
    if os_filter:
        filtered = filtered[filtered["Status OS"].astype(str).str.contains(os_filter, case=False, na=False)]

    open_at = filtered["Status"].map(_is_open)
    linked = filtered["OS vinculadas"] > 0
    open_os_count = sum(1 for xs in filtered["OS detalhe"] for o in xs if _is_open(_get(o, "status", "status_fechamento")))
    metrics = st.columns(6)
    metrics[0].metric("Atendimentos antigos", len(filtered))
    metrics[1].metric("Ainda abertos/pendentes", int(open_at.sum()))
    metrics[2].metric("Com OS vinculada", int(linked.sum()))
    metrics[3].metric("OS abertas/pendentes", open_os_count)
    metrics[4].metric("Sem OS", int((~linked).sum()))
    metrics[5].metric("Fechados/finalizados", int(filtered["Status"].map(_is_closed).sum()))

    visible = filtered.drop(columns=["_data", "Detalhe", "OS detalhe"], errors="ignore")
    st.subheader("Atendimentos")
    st.dataframe(visible, use_container_width=True, hide_index=True)
    st.download_button("Exportar CSV", visible.to_csv(index=False).encode("utf-8-sig"), f"atendimentos_antigos_{empresa}.csv", "text/csv")
    os_df = _os_rows(filtered)
    st.subheader("Ordens de Serviço vinculadas")
    if os_df.empty:
        st.info("Nenhuma OS vinculada aos atendimentos filtrados.")
    else:
        st.dataframe(os_df, use_container_width=True, hide_index=True)
        st.download_button("Exportar OS em CSV", os_df.to_csv(index=False).encode("utf-8-sig"), f"os_atendimentos_antigos_{empresa}.csv", "text/csv")
    try:
        from io import BytesIO
        out = BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            visible.to_excel(writer, index=False, sheet_name="Atendimentos")
            os_rows = [{"Atendimento": row["Atendimento"], **{k: v for k, v in o.items() if not isinstance(v, (dict, list))}} for _, row in filtered.iterrows() for o in row["OS detalhe"]]
            pd.DataFrame(os_rows).to_excel(writer, index=False, sheet_name="Ordens de Serviço")
        st.download_button("Exportar Excel", out.getvalue(), f"atendimentos_antigos_{empresa}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    except ImportError:
        st.caption("Exportação Excel requer openpyxl. CSV está disponível.")

    options = filtered["Atendimento"].astype(str).tolist()
    if options:
        selected = st.selectbox("Consultar detalhes do atendimento", options, key=f"reg_detail_{empresa}")
        row = filtered[filtered["Atendimento"].astype(str) == selected].iloc[0]
        with st.expander(f"Detalhes do atendimento {selected}", expanded=False):
            st.json(row["Detalhe"])
            st.markdown("**Ordens de Serviço vinculadas**")
            if row["OS detalhe"]:
                for item in row["OS detalhe"]:
                    st.json(item)
            else:
                st.write("Sem OS vinculada na lista consultada.")

    with st.expander("Histórico de Regularizações"):
        st.caption("Nenhuma operação de regularização foi registrada por esta aba. O fluxo de encerramento ainda não está disponível na integração documentada.")

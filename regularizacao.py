"""Consultas somente leitura para regularizacao de registros antigos HubSoft."""
import math

import hubsoft as h

def _os_page_result(response):
    """Extrai lista e metadados de paginação dos formatos usuais da API."""
    list_keys = {
        "data", "atendimento", "atendimentos", "ordem_servico", "ordens_servico",
        "ordensServico", "resultado", "resultados", "result", "results", "itens",
        "registros", "items", "content", "rows", "dados", "response",
    }
    record_keys = {"id_atendimento", "id_ordem_servico", "numero_atendimento", "protocolo", "numero_ordem_servico"}

    def walk(value, depth=0):
        if depth > 4 or not isinstance(value, dict):
            return None, {}
        meta = {key: value[key] for key in ("last_page", "lastPage", "total_pages", "totalPages", "current_page", "currentPage", "total") if key in value}
        for key in ("pagination", "paginatorInfo", "meta"):
            if isinstance(value.get(key), dict):
                _, nested_meta = walk(value[key], depth + 1)
                meta.update(nested_meta)
        for key, child in value.items():
            if key in list_keys and isinstance(child, list):
                return child, meta
        for key, child in value.items():
            if key in list_keys and isinstance(child, dict):
                items, child_meta = walk(child, depth + 1)
                meta.update(child_meta)
                if items is not None:
                    return items, meta
        for key, child in value.items():
            if isinstance(child, dict):
                items, child_meta = walk(child, depth + 1)
                meta.update(child_meta)
                if items is not None:
                    return items, meta
            elif isinstance(child, list) and child and isinstance(child[0], dict):
                if any(record_keys.intersection(item) for item in child if isinstance(item, dict)):
                    return child, meta
        return None, meta

    if isinstance(response, list):
        return response, {}
    items, meta = walk(response)
    if items is None:
        keys = list(response.keys()) if isinstance(response, dict) else type(response).__name__
        raise RuntimeError(
            "Resposta da consulta paginada não contém uma lista de registros reconhecida. "
            f"Estrutura recebida: {keys}. Verifique o corpo/status HTTP da resposta no Network."
        )
    return items, meta


def consultar_ordens_servico(keys, data_inicio, data_fim, progresso=None, page_size=10):
    """Consulta OS pela rota paginada e filtros enviados pelo usuário."""
    path = f"/api/v1/ordem_servico/consultar/paginado/{page_size}"
    body = {
        "data_inicio": data_inicio, "data_fim": data_fim,
        "tipo_data": "data_inicio_programado", "order_by": "data_inicio_programado",
        "order_by_key": "DESC", "agendas": [], "assinatura_cliente": None,
        "bairros": None, "cidades": [], "condominios": None,
        "fluxo_aprovacao_configuracao": [], "grupos_clientes": [],
        "grupos_clientes_servicos": [], "motivo_fechamento": [],
        "participantes": [], "periodos": [], "pop": [], "prioridade": [],
        "reservada": None, "servico": [], "servico_status": [],
        "status_ordem_servico": ["pendente", "aguardando_agendamento", "aguardando_aprovacao"],
        "tecnicos": [], "tipo_ordem_servicos": [], "usuario_abertura": [],
    }
    results = []
    page = 1
    while True:
        # O request capturado inclui payload JSON, indicando consulta via POST.
        status, response = h.api_call(keys, "POST", path, params={"page": page}, body=body)
        if status < 200 or status >= 300:
            raise RuntimeError(f"Consulta de OS falhou (HTTP {status}): {response}")
        items, meta = _os_page_result(response)
        results.extend(items)
        last_page = next((meta[k] for k in ("last_page", "lastPage", "total_pages", "totalPages") if meta.get(k) is not None), None)
        if last_page is None and meta.get("total") is not None:
            last_page = math.ceil(int(meta["total"]) / page_size)
        if progresso:
            progresso(min(page / int(last_page), 1.0) if last_page else 0.5 if len(items) < page_size else 0.0)
        if not items or (last_page is not None and page >= int(last_page)) or (last_page is None and len(items) < page_size):
            break
        page += 1
    if progresso:
        progresso(1.0)
    return results


def consultar_atendimentos_api(keys, data_inicio, data_fim, progresso=None, page_size=50):
    """Consulta atendimentos pela rota REST paginada compartilhada pelo usuário."""
    path = f"/api/v1/atendimento/consultar/paginado/{page_size}"
    body = {
        "usuario_abertura": None,
        "usuarios_responsaveis": [],
        "tipo_data": "data_cadastro",
        "order_by": "data_cadastro",
        "order_by_key": "DESC",
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "status_atendimento": [
            {
                "id_atendimento_status": 1,
                "prefixo": "pendente",
                "descricao": "Pendente",
            },
            {
                "id_atendimento_status": 2,
                "prefixo": "aguardando_analise",
                "descricao": "Aguardando Análise",
            },
        ],
        "tipo_pessoa": None,
        "disponibilidade_atendimento": [],
        "destino": None,
        "fluxo_atendimento": [],
        "etapas_fluxo": [],
    }
    results = []
    page = 1
    while True:
        status, response = h.api_call(keys, "POST", path, params={"page": page}, body=body)
        if status < 200 or status >= 300:
            raise RuntimeError(f"Consulta de atendimentos falhou (HTTP {status}): {response}")
        items, meta = _os_page_result(response)
        results.extend(items)
        last_page = next((meta[k] for k in ("last_page", "lastPage", "total_pages", "totalPages") if meta.get(k) is not None), None)
        if last_page is None and meta.get("total") is not None:
            last_page = math.ceil(int(meta["total"]) / page_size)
        if progresso:
            progresso(min(page / int(last_page), 1.0) if last_page else 0.5 if len(items) < page_size else 0.0)
        if not items or (last_page is not None and page >= int(last_page)) or (last_page is None and len(items) < page_size):
            break
        page += 1
    if progresso:
        progresso(1.0)
    return results


def consultar_atendimentos_e_os(keys, data_inicio="2015-01-01", data_fim="2024-12-31", progresso=None):
    """Consulta atendimentos e OS antigas/abertas na instância selecionada."""
    atendimentos = consultar_atendimentos_api(keys, data_inicio, data_fim, lambda p: progresso(p * .5) if progresso else None)
    os_list = consultar_ordens_servico(keys, data_inicio, data_fim, lambda p: progresso(.5 + p * .5) if progresso else None)
    return atendimentos, os_list


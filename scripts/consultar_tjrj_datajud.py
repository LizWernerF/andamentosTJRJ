"""Consulta processos no TJRJ (Datajud) e exporta andamentos atualizados."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from datajud_client import DatajudClient


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Consulta processos no TJRJ via Datajud.")
    parser.add_argument(
        "--input",
        required=True,
        help="Caminho do arquivo de entrada (.csv ou .json).",
    )
    parser.add_argument(
        "--output",
        default="outputs/andamentos_tjrj.csv",
        help="Caminho do arquivo CSV de saida.",
    )
    parser.add_argument(
        "--output-md",
        default="outputs/andamentos_tjrj_legivel.md",
        help="Caminho do arquivo Markdown de saida legivel.",
    )
    parser.add_argument(
        "--max-andamentos",
        type=int,
        default=5,
        help="Quantidade maxima de andamentos por processo na saida.",
    )
    return parser.parse_args()


def normalize_npu(raw: str) -> str:
    digits = re.sub(r"\D", "", (raw or ""))
    if len(digits) != 20:
        return raw.strip()
    return (
        f"{digits[0:7]}-{digits[7:9]}.{digits[9:13]}."
        f"{digits[13]}.{digits[14:16]}.{digits[16:20]}"
    )


def read_process_numbers(input_path: Path) -> list[str]:
    suffix = input_path.suffix.lower()
    if suffix == ".csv":
        return _read_csv_numbers(input_path)
    if suffix == ".json":
        return _read_json_numbers(input_path)
    if suffix == ".md":
        return _read_md_numbers(input_path)
    raise ValueError("Formato nao suportado. Use arquivo .csv, .json ou .md.")


def _read_csv_numbers(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV sem cabecalho. Use coluna 'numero_processo'.")

        normalized_fields = {field.lower(): field for field in reader.fieldnames}
        key = None
        for candidate in ("numero_processo", "numeroProcesso", "npu", "processo"):
            if candidate.lower() in normalized_fields:
                key = normalized_fields[candidate.lower()]
                break
        if not key:
            raise ValueError(
                "CSV precisa de coluna 'numero_processo' (ou numeroProcesso/npu/processo)."
            )

        numbers: list[str] = []
        for row in reader:
            value = (row.get(key) or "").strip()
            if value:
                numbers.append(normalize_npu(value))
        return numbers


def _read_json_numbers(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8") as f:
        payload = json.load(f)

    items = payload if isinstance(payload, list) else payload.get("processos", [])
    numbers: list[str] = []
    for item in items:
        if isinstance(item, str):
            numbers.append(normalize_npu(item))
            continue
        if isinstance(item, dict):
            value = (
                item.get("numero_processo")
                or item.get("numeroProcesso")
                or item.get("npu")
                or item.get("processo")
            )
            if value:
                numbers.append(normalize_npu(str(value)))
    return numbers


def _read_md_numbers(path: Path) -> list[str]:
    content = path.read_text(encoding="utf-8")
    # NPU no formato CNJ: NNNNNNN-DD.AAAA.J.TR.OOOO
    raw_numbers = re.findall(r"\b\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}\b", content)
    deduplicated: list[str] = []
    seen: set[str] = set()
    for number in raw_numbers:
        normalized = normalize_npu(number)
        if normalized in seen:
            continue
        seen.add(normalized)
        deduplicated.append(normalized)
    return deduplicated


def build_query(numero_processo: str) -> dict[str, Any]:
    digits = re.sub(r"\D", "", numero_processo)
    # O campo exato pode variar entre indices; usamos fallback em bool/should.
    return {
        "size": 1,
        "query": {
            "bool": {
                "should": [
                    {"term": {"numeroProcesso.keyword": numero_processo}},
                    {"term": {"numeroProcesso": numero_processo}},
                    {"term": {"numeroProcesso.keyword": digits}},
                    {"term": {"numeroProcesso": digits}},
                    {"term": {"processoNumeroFormatado.keyword": numero_processo}},
                    {"term": {"processoNumeroFormatado": numero_processo}},
                ],
                "minimum_should_match": 1,
            }
        },
    }


def parse_hits(response: dict[str, Any]) -> list[dict[str, Any]]:
    hits = (((response or {}).get("hits") or {}).get("hits")) or []
    return [hit.get("_source", {}) for hit in hits if isinstance(hit, dict)]


def parse_andamentos(source: dict[str, Any], max_items: int) -> list[dict[str, str]]:
    movimentos = source.get("movimentos") or source.get("movimentacoes") or []
    parsed: list[dict[str, str]] = []
    for mov in movimentos:
        if not isinstance(mov, dict):
            continue
        data = str(mov.get("dataHora") or mov.get("data") or "")
        nome = str(mov.get("nome") or mov.get("descricao") or mov.get("texto") or "")
        codigo = str(mov.get("codigo") or mov.get("id") or "")
        parsed.append(
            {
                "data": data,
                "descricao": nome.strip(),
                "codigo": codigo.strip(),
            }
        )

    parsed.sort(key=lambda x: x.get("data", ""), reverse=True)
    return parsed[:max_items]


def serialize_andamentos(andamentos: list[dict[str, str]]) -> str:
    return json.dumps(andamentos, ensure_ascii=False)


def format_datetime_br(value: str) -> str:
    if not value:
        return "Data nao informada"
    try:
        date_part = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(date_part)
        return dt.strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return value


def render_md_report(rows: list[dict[str, str]]) -> str:
    lines: list[str] = ["# Relatorio de Andamentos TJRJ", ""]
    for row in rows:
        numero = row.get("numero_processo_consultado", "")
        status = row.get("status_consulta", "")
        lines.append(f"## Numero do processo: {numero}")
        lines.append("Movimentos:")

        if status == "nao_encontrado":
            lines.append("- Nao encontrado no Datajud")
            lines.append("")
            continue
        if status == "erro":
            lines.append(f"- Erro: {row.get('erro', 'erro nao informado')}")
            lines.append("")
            continue

        try:
            andamentos = json.loads(row.get("andamentos_json", "[]"))
        except json.JSONDecodeError:
            andamentos = []

        if not andamentos:
            lines.append("- Sem movimentos retornados")
            lines.append("")
            continue

        for item in andamentos:
            data_fmt = format_datetime_br(str(item.get("data", "")))
            descricao = str(item.get("descricao", "")).strip()
            codigo = str(item.get("codigo", "")).strip()
            if not descricao:
                descricao = f"Movimento sem descricao (codigo {codigo or 'N/A'})"
            lines.append(f"- {data_fmt}: {descricao}")
        lines.append("")

    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    output_md_path = Path(args.output_md)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_md_path.parent.mkdir(parents=True, exist_ok=True)

    api_key = os.getenv("DATAJUD_API_KEY")
    if not api_key:
        raise RuntimeError("Defina DATAJUD_API_KEY no ambiente antes de executar.")

    process_numbers = read_process_numbers(input_path)
    if not process_numbers:
        raise RuntimeError("Nenhum processo encontrado no arquivo de entrada.")

    client = DatajudClient(api_key=api_key)
    rows: list[dict[str, str]] = []

    for number in process_numbers:
        row: dict[str, str] = {
            "numero_processo_consultado": number,
            "status_consulta": "",
            "numero_processo_retorno": "",
            "classe": "",
            "assunto": "",
            "orgao_julgador": "",
            "qtd_andamentos": "0",
            "andamentos_json": "[]",
            "erro": "",
            "consultado_em": datetime.now().isoformat(timespec="seconds"),
        }
        try:
            response = client.search(build_query(number))
            hits = parse_hits(response)
            if not hits:
                row["status_consulta"] = "nao_encontrado"
                rows.append(row)
                continue

            source = hits[0]
            andamentos = parse_andamentos(source, args.max_andamentos)
            assuntos = source.get("assuntos") or []
            assunto = ""
            if assuntos and isinstance(assuntos[0], dict):
                assunto = str(assuntos[0].get("nome", ""))

            classe = source.get("classe") or {}
            orgao = source.get("orgaoJulgador") or {}
            row.update(
                {
                    "status_consulta": "encontrado",
                    "numero_processo_retorno": str(
                        source.get("numeroProcesso")
                        or source.get("processoNumeroFormatado")
                        or number
                    ),
                    "classe": str(classe.get("nome", "")) if isinstance(classe, dict) else "",
                    "assunto": assunto,
                    "orgao_julgador": str(orgao.get("nome", "")) if isinstance(orgao, dict) else "",
                    "qtd_andamentos": str(len(andamentos)),
                    "andamentos_json": serialize_andamentos(andamentos),
                }
            )
        except Exception as exc:  # noqa: BLE001
            row["status_consulta"] = "erro"
            row["erro"] = str(exc)

        rows.append(row)

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "numero_processo_consultado",
                "status_consulta",
                "numero_processo_retorno",
                "classe",
                "assunto",
                "orgao_julgador",
                "qtd_andamentos",
                "andamentos_json",
                "erro",
                "consultado_em",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    md_report = render_md_report(rows)
    output_md_path.write_text(md_report, encoding="utf-8")

    print(f"Consulta concluida. CSV: {output_path} | MD: {output_md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# AGENTS.md

Guia curto para quem entra neste repositório, pessoa ou agente. A visão geral está no [README.md](README.md); os detalhes de cada parte estão nos READMEs citados abaixo. Aqui ficam só comandos e regras.

## O que é

FDE OS: pipeline de nove agentes que gera rascunhos de artefatos de engajamento (qualificação, descoberta, capacidade, arquitetura, guardrails, QA, escala). Cada artefato é uma proposta que uma pessoa revisa.

## Comandos

- Testes do engine: `uv run pytest`, dentro de `engine/`. Ver [engine/README.md](engine/README.md).
- Testes da plataforma: `npm test`, dentro de `platform/`. Roda a mesma suíte do engine. Ver [platform/README.md](platform/README.md).
- Instalação: `uv sync` em `engine/` e `npm install` em `platform/`. Ver [platform/README.md](platform/README.md).
- Comandos do engine: `uv run fde-engine <comando>`. Lista completa em [engine/README.md](engine/README.md).

## Engine e platform

- `engine/`: Python. Os nove agentes, o pipeline e o renderizador do relatório.
- `platform/`: TypeScript (Next.js). Interface, dashboard e rotas que chamam o engine por subprocesso.

## Regras

- O HTML do relatório não é fonte de verdade. A fonte é o markdown dos agentes e os artefatos de fase guardados no banco; o HTML é montado de novo a cada pedido (`render-report`). Corrija a origem, não o HTML.
- `platform/.env.local` é o único lugar de chave de modelo. Nunca grave chave em banco de dados nem no repositório, e não leia nem imprima esse arquivo.
- Material de cliente fica em `harness/engagements/<cliente>/`, ignorado pelo git. Não o commite nem o copie para fora da máquina.
- Não rode `npm audit fix --force`: quebra o build (ver [platform/README.md](platform/README.md)).
- Prompts dos agentes são arquivos Markdown em `engine/fde_engine/prompts/`; nomes e fases ficam em `roster.json`.
- Regra nova em `engine/fde_engine/markdown.py` pede caso correspondente em `engine/tests/test_markdown.py`.
- Commit, push, merge e deploy são decisões humanas.

<!-- factory:memoria:inicio -->
## Aprendido pela Factory

_Atualizado pela Super Factory no card C-33 (2026-12-01). Os fatos foram medidos no sandbox; as notas foram relatadas pelo agente e não medidas. Revise no PR: o que você mesclar passa a guiar os próximos cards. A Factory só reescreve este bloco; edite à vontade fora dele._

### Como rodar
- Projeto na subpasta `platform` (os comandos abaixo já entram nela).
- Instalar: `cd 'platform' && npm ci`
- Testar: `cd 'platform' && npm run test` (passou no card C-33)
- Lint: `cd 'platform' && npm run lint`
- Build: `cd 'platform' && npm run build`

### Notas
- o comando `npm run test` da platform roda o pytest do engine via `uv run --directory ../engine pytest`; é preciso ter `uv` instalado no PATH. _(C-33)_
- o container não traz `uv` nem `pytest` por padrão; `pip install uv` resolve, e depois `uv sync` dentro de `engine/`. _(C-33)_

<!-- factory:memoria:fim -->

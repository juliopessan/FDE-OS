# Memória da Super Factory

Este arquivo guarda o que a Factory aprendeu trabalhando neste repositório. Ele entra pelos pull requests dela: só vale o que uma pessoa mesclou.

<!-- factory:memoria:inicio -->
## Aprendido pela Factory

_Atualizado pela Super Factory no card C-31 (2026-12-01). Os fatos foram medidos no sandbox; as notas foram relatadas pelo agente e não medidas. Revise no PR: o que você mesclar passa a guiar os próximos cards. A Factory só reescreve este bloco; edite à vontade fora dele._

### Como rodar
- Projeto na subpasta `platform` (os comandos abaixo já entram nela).
- Instalar: `cd 'platform' && npm ci`
- Testar: `cd 'platform' && npm run test` (passou no card C-31)
- Lint: `cd 'platform' && npm run lint`
- Build: `cd 'platform' && npm run build`

### Notas
- `uv` pode não estar no PATH do container; instale com `pip install uv`, depois rode `uv sync` em engine/ antes de `uv run pytest`. _(C-31)_
- `npm run test` em platform/ roda `uv run --directory ../engine pytest`, então o mesmo pré-requisito de `uv` vale para o teste do repositório. _(C-31)_

<!-- factory:memoria:fim -->

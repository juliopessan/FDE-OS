# Memória da Super Factory

Este arquivo guarda o que a Factory aprendeu trabalhando neste repositório. Ele entra pelos pull requests dela: só vale o que uma pessoa mesclou.

<!-- factory:memoria:inicio -->
## Aprendido pela Factory

_Atualizado pela Super Factory no card C-32 (2026-12-01). Os fatos foram medidos no sandbox; as notas foram relatadas pelo agente e não medidas. Revise no PR: o que você mesclar passa a guiar os próximos cards. A Factory só reescreve este bloco; edite à vontade fora dele._

### Como rodar
- Projeto na subpasta `platform` (os comandos abaixo já entram nela).
- Instalar: `cd 'platform' && npm ci`
- Testar: `cd 'platform' && npm run test` (passou no card C-32)
- Lint: `cd 'platform' && npm run lint`
- Build: `cd 'platform' && npm run build`

### Notas
- `npm run test` no platform chama `uv run --directory ../engine pytest`; se der código 127, instale o uv (`pip install uv`). _(C-32)_
- ligar o typecheck ao CI fica para depois do PR #4 entrar na main (fora deste card). _(C-32)_

<!-- factory:memoria:fim -->

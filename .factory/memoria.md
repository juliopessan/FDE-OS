# Memória da Super Factory

Este arquivo guarda o que a Factory aprendeu trabalhando neste repositório. Ele entra pelos pull requests dela: só vale o que uma pessoa mesclou.

<!-- factory:memoria:inicio -->
## Aprendido pela Factory

_Atualizado pela Super Factory no card C-34 (2026-12-01). Os fatos foram medidos no sandbox; as notas foram relatadas pelo agente e não medidas. Revise no PR: o que você mesclar passa a guiar os próximos cards. A Factory só reescreve este bloco; edite à vontade fora dele._

### Como rodar
- Projeto na subpasta `platform` (os comandos abaixo já entram nela).
- Instalar: `cd 'platform' && npm ci`
- Testar: `cd 'platform' && npm run test` (passou no card C-34)
- Lint: `cd 'platform' && npm run lint`
- Build: `cd 'platform' && npm run build`

### Notas
- `npm run test` em `platform/` chama `uv run --directory ../engine pytest`; em container sem `uv`, instale com `python3 -m pip install uv` antes. _(C-34)_
- a suíte Python de `engine/tests` (55 testes) é a que `npm run test` executa. _(C-34)_

<!-- factory:memoria:fim -->

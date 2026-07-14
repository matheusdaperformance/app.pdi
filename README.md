# App de PDI — executável (MVP)

Backend real (FastAPI + SQLite) **com frontend funcional** (HTML/JS puro,
sem build) implementando o fluxo completo descrito em
`especificacao_completa_app_pdi.md`: cadastro de vendedores, Raio-X, geração
de PDI via motor de decisão, acompanhamento de ações e revisão de ciclo.

## O que já funciona

- **Frontend**: dashboard do time, cadastro de vendedor, formulário de Raio-X,
  seletor manual de causa raiz + perfil (substituto temporário do Matheus),
  visualização do PDI, checklist de status de cada ação, revisão de ciclo
  com resultado (evoluiu/manteve/piorou), banner de sugestão de consolidação coletiva.
- **Backend**: todos os endpoints descritos abaixo, com o motor de decisão
  real integrado (`motor_decisao.gerar_pdi`).

## O que ainda NÃO está implementado (próximos passos)

- Autenticação (login de gestor/admin) — hoje é uma loja única, sem login
- Chat do Matheus — hoje `causa_raiz` é escolhida manualmente num dropdown na tela
- Job automático de "dia 30" — a revisão de ciclo é manual, pelo botão na tela
- Múltiplas lojas / visão de admin

## Como rodar

```bash
pip install -r requirements.txt
uvicorn main:app --reload
```

Depois, abra **http://localhost:8000/ui/** no navegador — essa é a interface completa.

A documentação interativa da API (Swagger) continua em `http://localhost:8000/docs`,
caso queira testar os endpoints diretamente.

O banco é um arquivo SQLite (`pdi.db`), criado automaticamente na primeira execução.
Para recomeçar do zero, apague esse arquivo.

## Fluxo de uso pela interface

1. Abra `/ui/` — uma loja padrão ("Loja Centro") é criada automaticamente na primeira vez.
2. Cadastre um vendedor pelo campo no final da lista.
3. Clique no vendedor → preencha o Raio-X (notas de 0 a 10 por fase) → "Salvar Raio-X".
4. Escolha a causa raiz e o perfil do vendedor (isso hoje simula o que o Matheus vai
   decidir automaticamente no futuro) → "Gerar PDI".
5. O plano de ação aparece — você pode mudar o status de cada ação no dropdown.
6. Quando quiser fechar o ciclo, preencha o Raio-X de revisão na parte de baixo da tela
   e clique em "Fechar ciclo e revisar" — o sistema calcula o resultado automaticamente.
7. Volte ao dashboard para ver o progresso do time e sugestões de consolidação coletiva
   (aparecem quando 2+ vendedores têm a mesma ferramenta/fase no PDI ativo).

## Fluxo de teste via curl (alternativa à interface)

```bash
curl -X POST localhost:8000/lojas -H "Content-Type: application/json" \
  -d '{"nome": "Loja Centro"}'

curl -X POST localhost:8000/vendedores -H "Content-Type: application/json" \
  -d '{"loja_id": "LOJA_ID", "nome": "Rafael Mendes"}'

curl -X POST localhost:8000/vendedores/VENDEDOR_ID/raiox -H "Content-Type: application/json" \
  -d '{"score_abordagem": 7.5, "score_sondagem": 3.2, "score_oferta": 6.0, "score_negociacao": 6.5, "score_fechamento": 7.0, "score_posvenda": 8.0}'

curl -X POST localhost:8000/vendedores/VENDEDOR_ID/ciclos -H "Content-Type: application/json" \
  -d '{"causa_raiz": "imperícia", "perfil_vendedor": "grupo_desenvolvimento"}'
```

## Arquivos

- `static/index.html` — frontend (dashboard, PDI, revisão de ciclo), HTML/CSS/JS puro
- `main.py` — API, todos os endpoints, serve o frontend em `/ui`
- `models.py` — schema SQLAlchemy (versão simplificada do schema completo do doc de especificação)
- `database.py` — configuração do SQLite
- `motor_decisao.py` — o motor de decisão (mesmo módulo testado em `test_motor_decisao.py`)


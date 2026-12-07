# Mapeamento de Processos · Rede Oftalmo × SKEMA Consultoria Júnior

Site de entrega (React + Vite + TypeScript + Tailwind + Recharts + bpmn-js).

## Rodar
```
npm install
npm run dev        # desenvolvimento
npm run build      # gera /dist (pronto para Vercel; framework: Vite)
```

## Dados — nada digitado à mão
`npm run data` (Python 3 + openpyxl) lê **`source/`** e gera `public/data/*.json` e `public/bpmn/*.bpmn`:
- `source/Cronoanalise_Rede_Oftalmo.xlsx` → medições por etapa (`measurements.json`)
- `source/*.bpm` (Bizagi) → convertidos de XPDL para BPMN 2.0, preservando posições, raias e setas
Para atualizar: substitua os arquivos em `source/`, rode `npm run data` e `npm run build`.

## Logos
Logos em `public/logos/` (`skema-branca.png`, `skema.png`, `rede-oftalmo.png`); troque por arquivos oficiais mantendo os nomes. Identidade: Brand Book SKEMA (azul #1d2a61, off-white #f6f5f3, verde-menta #80bba9 só em detalhes, Montserrat) — tokens no topo de `src/index.css`.

## Estrutura do site (versão 4.0)
- **Abertura com resultados** (`Hero.tsx`): KPIs que contam até o valor e as etapas mais longas; botão **Iniciar jornada** (também na barra superior) leva direto à animação, sem precisar rolar a página.
- **Resultados que aparecem ao rolar** (`Reveal.tsx`, `Explorer.tsx`): o gráfico muda de leitura (média, mediana, maior tempo, nº de medições) conforme a rolagem e também por clique, com as barras reordenando em animação.
- **Jornada do paciente** (`Journey.tsx`, `Patient.tsx`, `lib/walk.ts`): o paciente percorre o fluxo real (grafo do BPMN). **Em cada decisão a pessoa escolhe o caminho** (botões ou teclas 1/2), pode voltar e escolher o outro. Setas ← → navegam. Três visuais de paciente.
- **Fluxograma** (`BpmnViewer.tsx`): botão "Percorrer o fluxo escolhendo os caminhos" destaca o percurso no diagrama.
- A seção "Notas sobre os dados" foi removida do site.

## Dados
`source/Medicoes_Rede_Oftalmo.xlsx` (abas 1ºandar e 2ºandar) substitui a antiga cronoanálise: tempos como “2:17” são lidos como 2 min 17 s; “Pós-consulta” passou a se chamar “Atendimento Córnea” e agora é associado ao processo de córnea (raia do médico); a aba 2ºandar traz a Recepção ampliada e as etapas da Retina. `processes.json` agora inclui as ligações (`flows`) do fluxograma, usadas para o percurso.
- Campo visual: durações com fórmula errada foram recalculadas a partir de início/fim; valores inválidos foram desconsiderados.
- Teste de lente não tem medições; mostra só o fluxograma e o tempo escrito no diagrama. Retina não tem fluxograma: aparece só nos resultados.
- `Agenda_horarios.xlsx` só confere que seus tempos já estão na cronoanálise.

## v4.5
`source/Medicoes_Rede_Oftalmo.xlsx` atualizado (novas medições; valores digitados como “09;05” ou “24:50” são recuperados). A página inicial ganhou a seção “Quanto dura cada tarefa” (tempo médio e nº de medições por etapa) e a tabela “Etapas do fluxograma” de cada processo mostra o tempo médio por tarefa (“sem medição” quando não há cronometragem). Retina do Dr. Mário foi unificada em Consultório Retina; a coluna ociosa do Atendimento Córnea foi removida.

## v4.6
Planilha `Medicoes_Rede_Oftalmo.xlsx` atualizada (1ºandar: 150 linhas). As colunas foram renomeadas para Recepção Glaucoma, Recepção Córnea e Recepção Retina (mesmas colunas de antes). Valores inválidos ficam listados na etapa: consulta de glaucoma de “1800:00” (linha 47) e duas paquimetrias com início = fim.

## v4.7
Fluxogramas novos em `source/` (`Glaucoma.bpmn`, `Cornea.bpmn`, `Retina.bpmn`; Teste de lente inalterado): Glaucoma 23 tarefas, Córnea 19, Retina 25 (agora com fluxograma próprio e percurso interativo; decisões “inclusivas” são tratadas como escolha de caminho). Planilha 3: nova etapa Córnea Consulta, OCT da Retina (2º andar), colunas do 1º andar deslocadas (OCT V–X, Paquimetria Y–AA, Campo visual AB–AD, Retinografia AE–AG, Recepção Córnea AH–AJ); tempos digitados como texto (“25:09”) são lidos. As ligações etapa↔tarefa estão em `LINK`/`RETLINK`/`CORLINK` no `build_data.py`.

## v4.8
Planilha `Medicoes_Rede_Oftalmo.xlsx` (versão de 07/12) aplicada. Mudanças no 2º andar: a aba deixou de ter Ecobiometria; colunas remapeadas (Recepção Retina G–H, OCT J–K, Biometria M–N, OPA P–Q, Angiografia S–T, Retinografia V–W). Totais: OCT (Retina) 103, Retinografia (Retina) 103, Biometria 48, Recepção Retina 36, Angiografia 27, OPA 19, Consultório Retina 9. 1º andar: Córnea Consulta 100, Pentacam 102, Paquimetria 100 (3 valores descartados).

## v4.9
- Novos BPMNs de Glaucoma, Córnea e Retina e nova planilha de medições (`source/`). A única mudança de texto num fluxograma é a tarefa do médico no Glaucoma, que agora cita o TSH.
- 1º andar: as 14 etapas chegaram a 100 ou mais medições (1625 válidas). Retina: Angiografia (50) e OPD (54) ainda abaixo da meta.
- A seção de cronograma mostra o estado "meta atingida" quando não faltam medições.
- Correção: trocar de processo pelo menu não derruba mais a página de medições.

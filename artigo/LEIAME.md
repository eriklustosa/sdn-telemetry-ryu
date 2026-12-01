# Como compilar o artigo (Overleaf)

1. No Overleaf, clique em **New Project → Templates** e procure por **"SBC"**. Abra o template oficial de artigos da Sociedade Brasileira de Computação, que já traz os arquivos `sbc-template.sty` e `sbc.bst`.
   - Outra opção é baixar o pacote LaTeX do template no site da SBC (procure "modelo para publicação de artigos SBC") e enviá-lo para um projeto em branco.
2. Substitua o arquivo `.tex` principal do template pelo `main.tex` desta pasta e envie também o `referencias.bib`.
3. Crie no projeto uma pasta `figuras/` e envie para ela o `artigo/figuras/fig_telemetria.pdf` (cópia de `resultados_2s/graficos/fig_telemetria.pdf`).
   Enquanto uma figura não existir, o PDF mostra um quadro vermelho no lugar dela, então dá para compilar desde já.
4. Compile com **pdfLaTeX**. O BibTeX roda automaticamente no Overleaf.

Tudo o que ainda falta preencher aparece no PDF em **vermelho, como [PENDENTE: ...]**. No código-fonte, procure por `\pendente`.

**Limite de páginas:** o enunciado pede de 4 a 6 páginas. Confira a contagem depois de inserir os resultados.

# Mosaicos S2GM

Página para encomendar e descarregar mosaicos Sentinel-2 do S2GM (Sentinel-2 Global Mosaic, do Copernicus).

![Página da aplicação](docs/aplicacao.png)

## O que é preciso

1. **Windows com Python 3.11 ou mais recente.** Na instalação do Python, marca a opção que o acrescenta ao PATH, porque o `INICIAR.bat` chama `python`.
2. **Os pacotes de Python.** Na pasta da aplicação: `pip install -r requirements.txt`
3. **Uma conta no S2GM, que também dá acesso à API (a ligação que a aplicação usa para fazer os pedidos).**
   - Abre https://s2gm.land.copernicus.eu e carrega no botão de início de sessão, no canto superior direito.
   - Escolhe o registo, preenche o formulário e confirma a conta no link que recebes por email.
   - A API usa o mesmo utilizador e a mesma palavra-passe do site. Não há chave à parte.
4. **O ficheiro `credenciais.txt`, na pasta acima da aplicação**, com duas linhas: na 1.ª o utilizador, na 2.ª a palavra-passe. O `credenciais.txt` desta pasta é só um exemplo com dados fictícios: copia-o para a pasta acima e escreve a tua conta nessa cópia. Nunca escrevas a conta real no exemplo, porque ele está no GitHub.
5. **Ligação à internet**, para o S2GM e para o mapa e a procura de lugares do OpenStreetMap. O OpenStreetMap não pede conta.

As pastas ficam assim:

```
copernicus_mosaic/
├── credenciais.txt   (a tua conta)
├── S2GM/             (esta aplicação)
└── ...               (os mosaicos descarregados)
```

O registo e a API estão descritos no [manual do S2GM](https://land.copernicus.eu/en/technical-library/sentinel-2-global-mosaic-product-user-manual/@@download/file).

## Abrir

Duplo clique em `INICIAR.bat`. A página abre em http://127.0.0.1:8013. Para fechar, fecha a janela preta.

## Usar

1. Escreve o lugar e carrega em «Procurar». O mapa mostra a área; podes corrigir os quatro limites.
2. Escolhe as datas, a resolução e o formato.
3. «Encomendar e descarregar» pede confirmação, envia, espera e descarrega. Cada pedido conta para a quota.
4. Em «Os meus pedidos», «Descarregar» vai buscar um pedido já feito, sem encomendar de novo.

Se fechares a janela preta, o pedido continua no S2GM. Descarrega-o depois em «Os meus pedidos».

## Ficheiros

- `app.py`: a página
- `s2gm.py`: ligação ao S2GM (API descrita no capítulo 5 do manual), procura do lugar no OpenStreetMap e descarga
- `assets/estilo.css`: aspeto da página
- `credenciais.txt`: exemplo com dados fictícios
- `requirements.txt`: pacotes de Python (`pip install -r requirements.txt`)
- `docs/aplicacao.png`: imagem da aplicação

A conta vem de `credenciais.txt`, na pasta acima (1.ª linha: utilizador; 2.ª linha: palavra-passe). Os mosaicos ficam também na pasta acima, cada um na sua pasta.

## Limites do S2GM

- Área até 10 x 10 graus por pedido.
- Quota inicial de 10 pedidos por dia para cada conta nova. Para a aumentar, escreve ao apoio do S2GM: support-s2gm@acri-st.fr (manual do S2GM, versão 2.7, secção 7.4).
- Um pedido igual a outro já feito é recusado.

## Licença

O código está sob a licença [MIT](LICENSE), de Ronaldo. Os mosaicos do S2GM e os dados do OpenStreetMap seguem as condições das respetivas fontes.

"""Lê a lista de notas de um PDF ou de texto colado."""
import re

CNPJ_RE = re.compile(r"\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}|\d{3}\.?\d{3}\.?\d{3}-?\d{2}")
VALOR_RE = re.compile(r"R\$\s*([\d.]+,\d{2})|(?<![\d/.-])(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})(?![\d])")


def texto_pdf(caminho):
    from pypdf import PdfReader
    return "\n".join(p.extract_text() or "" for p in PdfReader(caminho).pages)


def _valor(s):
    m = VALOR_RE.search(s)
    if not m:
        return None
    return float((m.group(1) or m.group(2)).replace(".", "").replace(",", "."))


def ler(texto):
    """Devolve (notas, ignoradas). Cada nota: {unidade, cnpj, descricao, valor}."""
    linhas = [l.strip() for l in texto.replace("\r", "").split("\n")]
    ignoradas = [l.split(" - ")[0].strip() for l in linhas if re.search(r"n[ãa]o emitir", l, re.I)]
    linhas = [l for l in linhas if l and not re.search(r"n[ãa]o emitir", l, re.I)]

    if any(re.match(r"(?i)^cnpj\s*:?", l) for l in linhas):
        return _blocos(linhas), ignoradas
    junto = " ".join(linhas)
    if len(CNPJ_RE.findall(junto)) == 1 and re.search(r"(?i)e-?mail|cep|endere[çc]o|tomador|raz[ãa]o social|inscri[çc][ãa]o", junto):
        nota = _avulso(junto)  # texto solto (e-mail, mensagem, cópia de outra nota): uma nota só
        return ([nota] if nota else []), ignoradas
    return _simples(linhas), ignoradas


# Campos opcionais de cadastro do cliente ("Rótulo: valor"), guardados no cliente ao importar
CADASTRO = (("nome", r"(nome|raz[ãa]o social)"), ("email", r"e-?mail"), ("fone", r"telefone"),
            ("im", r"inscri[çc][ãa]o municipal|im"), ("cep", r"cep"), ("logradouro", r"(endere[çc]o|logradouro|rua)"),
            ("numero", r"(n[úu]mero|n[ºo°])"), ("complemento", r"complemento"), ("bairro", r"bairro"),
            ("municipio", r"(munic[íi]pio|cidade)"), ("uf", r"(uf|estado)"), ("info", r"informa[çc][õo]es complementares"))


def _cadastro(l):
    for campo, rot in CADASTRO:
        m = re.match(rf"(?i)^(?:{rot})\s*:\s*(?P<v>.+)$", l)
        if m:
            return campo, m.group("v").strip()
    return None, None


def _blocos(linhas):
    notas, atual, campo = [], None, None
    for i, l in enumerate(linhas):
        low = l.lower()
        if atual is not None and not low.startswith(("cnpj", "descri", "valor")):
            k, v = _cadastro(l)
            if k:
                atual.setdefault("cliente", {})[k] = v
                campo = None
                continue
        if low.startswith("cnpj"):
            unidade = linhas[i - 1] if i else ""
            atual = {"unidade": unidade, "cnpj": "", "descricao": "", "valor": None}
            notas.append(atual)
            resto = l.split(":", 1)[1] if ":" in l else ""
            m = CNPJ_RE.search(resto)
            atual["cnpj"] = m.group(0) if m else ""
            campo = "cnpj" if not m else None
        elif atual is None:
            continue
        elif low.startswith("descri"):
            atual["descricao"] = l.split(":", 1)[1].strip() if ":" in l else ""
            campo = "descricao"
        elif low.startswith("valor"):
            v = _valor(l)
            atual["valor"] = v
            campo = "valor" if v is None else None
        elif campo == "cnpj":
            m = CNPJ_RE.search(l)
            if m:
                atual["cnpj"], campo = m.group(0), None
        elif campo == "valor":
            atual["valor"], campo = _valor(l), None
        elif campo == "descricao":
            nxt = linhas[i + 1].lower() if i + 1 < len(linhas) else ""
            if nxt.startswith("cnpj"):  # é o título do próximo bloco
                campo = None
            else:
                atual["descricao"] = (atual["descricao"] + " " + l).strip()
    return [n for n in notas if n["cnpj"] and n["valor"]]


def _simples(linhas):
    """Uma nota por linha: 'unidade  CNPJ  valor' em qualquer ordem."""
    notas = []
    for l in linhas:
        m = CNPJ_RE.search(l)
        v = _valor(CNPJ_RE.sub(" ", l))
        if not (m and v):
            continue
        unidade = VALOR_RE.sub(" ", CNPJ_RE.sub(" ", l)).replace("R$", " ")
        unidade = re.sub(r"\s*[;|,\t-]+\s*$|^\s*[;|,\t-]+\s*", "", re.sub(r"\s{2,}", " ", unidade)).strip(" ;|,-\t")
        notas.append({"unidade": unidade, "cnpj": m.group(0), "descricao": "", "valor": v})
    return notas


ROTULOS = re.compile(r"(?i)\b(tomador(?: de servi[çc]os?)?|nome\s*/\s*raz[ãa]o social|raz[ãa]o social|nome|cpf\s*/\s*cnpj|cnpj|cpf|"
                     r"endere[çc]o|munic[íi]pio|uf|e-?mail|inscri[çc][ãa]o municipal|cep|valor(?: total)?|telefone)\s*:")


def _avulso(t):
    """Junta as informações de um texto embaralhado: CNPJ, nome, endereço, CEP, e-mail, IM, valor e período."""
    m = CNPJ_RE.search(t)
    if not m:
        return None
    cli = {}
    e = re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", t)
    if e:
        cli["email"] = e.group(0).rstrip(".")
    c = re.search(r"(?i)cep\s*:?\s*(\d{5}-?\d{3})", t) or re.search(r"\b(\d{5}-\d{3})\b", t)
    if c:
        cli["cep"] = c.group(1)
    im = re.search(r"(?i)inscri[çc][ãa]o municipal\s*:?\s*(?:\S+@\S+\s*)?([\d][\d.\-/]{3,})", t) or re.search(r"\b(\d\.\d{3}\.\d{3}-\d)\b", t)
    if im:
        cli["im"] = im.group(1).strip(".")
    uf = re.search(r"(?i)\buf\s*:?\s*([A-Z]{2})\b", t)
    if uf:
        cli["uf"] = uf.group(1).upper()
    # nome: a sequência em maiúsculas logo antes do CNPJ, sem os rótulos
    antes = re.sub(r"(?i)tomador(?:\s+de\s+servi[çc]os?)?|dados do (?:tomador|cliente)", " ", ROTULOS.sub(" ", t[:m.start()]))
    nome = re.findall(r"[A-ZÀ-Ý0-9][A-ZÀ-Ý0-9&.,'/ -]{2,}", antes)
    if nome:
        cli["nome"] = re.sub(r"\s{2,}", " ", nome[-1]).strip(" -,/")
    # endereço: "RUA ... 77 - BAIRRO - CEP"
    end = re.search(r"(?i)endere[çc]o\s*:(.*?)(?:cep\s*:|$)", t)
    if end:
        txt = ROTULOS.sub(" ", end.group(1)).strip(" -")
        p = re.match(r"(.+?)\s+(\d+[A-Za-z]?)\s*(?:-\s*(.+?))?\s*-?\s*$", txt)
        if p:
            cli["logradouro"], cli["numero"] = p.group(1).strip(" ,"), p.group(2)
            if p.group(3):
                cli["bairro"] = p.group(3).strip(" -")
    depois_cep = re.search(r"(?i)cep\s*:?\s*\d{5}-?\d{3}\s+([A-Za-zÀ-ÿ ]+?)\s+uf\s*:", t)
    if depois_cep:
        cli["municipio"] = depois_cep.group(1).strip()
    v = re.search(r"(?i)valor[^\d]{0,20}?([\d.]+,\d{2})", t)
    valor = _valor("R$ " + v.group(1)) if v else max((_valor(x) for x in re.findall(r"R\$\s*[\d.]+,\d{2}", t)), default=None)
    if not valor:
        return None
    nota = {"unidade": "", "cnpj": m.group(0), "descricao": "", "valor": valor, "cliente": cli}
    datas = re.findall(r"\b(\d{2}/\d{2}/\d{4})\b", t)
    if len(datas) >= 2:
        nota["periodo"] = (datas[0], datas[1])
    return nota

"""Signal lexicon for problem/demand detection (English and Portuguese).

Each pattern is matched against *folded* text (lowercase, accents stripped) so a
single expression covers both "não" and "nao".

Design rule: a pattern must express a *need, complaint or gap*, not merely mention
a topic. Mentioning "spreadsheet" is not a signal; "I do this manually in a
spreadsheet every week" is. Every pattern is therefore anchored on affect,
absence, repetition or explicit request.
"""
import re

# category -> list of (pattern, weight). Weight 3 = unambiguous demand statement,
# 2 = strong, 1 = supporting evidence that only counts alongside another signal.
SIGNALS = {
    # Someone states the problem hurts them.
    "complaint": [
        (r"\b(?:i|we) (?:hate|despise|loathe|really dislike)\b", 3),
        (r"\b(?:it|this|that) (?:is )?(?:so |really |very )?(?:frustrating|annoying|painful|miserable)\b", 2),
        (r"\b(frustrating|annoying|infuriating|exasperating|painful)\b", 1),
        (r"\b(?:drives me (?:crazy|nuts)|makes me want to)\b", 2),
        (r"\b(?:i|we) (?:struggle|struggled|struggling) (?:with|to)\b", 2),
        (r"\b(?:nightmare|hell|headache|mess)\b", 1),
        (r"\b(?:keeps? (?:breaking|failing|crashing)|constantly (?:breaks|fails|crashes))\b", 3),
        (r"\b(?:doesn'?t|does not|won'?t) work (?:for|when|with|as)\b", 2),
        (r"\b(?:broken|unusable|useless|worthless)\b", 1),
        (r"\bod(ei|eio|iam) (?:muito )?\b", 2),
        (r"\b(?:horrivel|pessimo|terrivel|insuportavel|um inferno)\b", 2),
        (r"\b(?:nao funciona|nao serve|trava (?:sempre|direto)|vive travando)\b", 3),
        (r"\b(?:perco (?:muito )?tempo|perdemos (?:muito )?tempo|perda de tempo)\b", 3),
        (r"\b(?:dor de cabeca|quebra-galho|gambiarra)\b", 1),
    ],
    # Work that is repeated by hand — the classic automation demand.
    "manual_work": [
        (r"\b(?:manually|by hand|hand-?copy|copy(?:ing)? and past(?:e|ing))\b", 3),
        (r"\b(?:we|i|they) (?:do|does|run|check|update|enter|type|fix) (?:it |this |them )?(?:all )?(?:manually|by hand)\b", 3),
        (r"\b(?:every (?:single )?(?:day|week|month|morning|friday|monday|quarter))\b", 2),
        (r"\b(?:each (?:time|month|week|day)|on a (?:daily|weekly|monthly) basis)\b", 2),
        (r"\b(?:over and over|again and again|repetitive|tedious|time-?consuming|busywork)\b", 2),
        (r"\b(?:manualmente|na mao|a mao|de forma manual)\b", 3),
        (r"\b(?:toda (?:semana|sexta|segunda)|todo (?:dia|mes)|todos os dias)\b", 2),
        (r"\b(?:trabalhoso|repetitivo|manual e lento|retrabalho)\b", 2),
        (r"\b(?:copiar e colar|copia e cola|planilha (?:de )?controle)\b", 2),
    ],
    # The thing being asked for does not exist / cannot be found.
    "unmet_need": [
        (r"\bwhy (?:doesn'?t|does not|isn'?t|is not) (?:this|there|it|anyone)\b", 3),
        (r"\bi wish (?:there (?:was|were)|i (?:had|could)|someone would)\b", 3),
        (r"\b(?:there (?:must|has to) be a better way|surely there'?s a better way)\b", 3),
        (r"\b(?:can'?t|cannot|couldn'?t) (?:find|locate) (?:a|any|such|anything|one)\b", 2),
        (r"\b(?:no|not a single|there is no) (?:good |decent |real )?(?:tool|app|software|service|product|solution|alternative|way)\b", 3),
        (r"\b(?:nobody|no one) (?:makes|builds|offers|sells)\b", 3),
        (r"\b(?:doesn'?t exist|does not exist|nothing (?:exists|out there))\b", 3),
        (r"\b(?:is there|are there) (?:an?y? |a )?(?:tool|app|software|service|library|way|platform|saas)\b", 2),
        (r"\b(?:looking for|searching for|in search of|hunting for) (?:a|an|some)\b", 2),
        (r"\b(?:nao existe|nao ha|nao tem) (?:uma? |nenhum[a]? )?(?:ferramenta|aplicativo|sistema|solucao|servico|produto|alternativa)\b", 3),
        (r"\b(?:gostaria que existisse|queria que existisse|deveria existir|falta (?:uma?|de))\b", 3),
        (r"\b(?:estou|estamos) (?:procurando|buscando|a procura de)\b", 2),
        (r"\b(?:ninguem (?:faz|oferece|vende)|nao consigo encontrar)\b", 3),
        (r"\b(?:existe|tem) (?:algum[a]? )?(?:ferramenta|aplicativo|sistema|servico)\b", 1),
    ],
    # Price is the barrier.
    "expensive": [
        (r"\b(?:too|way too|far too|insanely|ridiculously) (?:expensive|pricey|costly)\b", 3),
        (r"\b(?:overpriced|price gouging|costs? a fortune|costs? an arm)\b", 3),
        (r"\b(?:can'?t|cannot) afford\b", 2),
        (r"\b(?:cheaper|free) alternative\b", 2),
        (r"\$\s?\d{2,}[^\n]{0,40}(?:per|a) (?:month|user|seat)\b", 1),
        (r"\b(?:caro demais|muito caro|absurdamente caro|preco abusivo|nao tenho como pagar)\b", 3),
        (r"\b(?:alternativa (?:mais )?barata|gratuito|sem custo)\b", 1),
    ],
    # Tool exists but the experience is bad.
    "bad_experience": [
        (r"\b(?:confusing|clunky|unintuitive|cumbersome|bloated|cluttered)\b", 2),
        (r"\b(?:hard|difficult|painful) to (?:use|configure|set up|integrate)\b", 2),
        (r"\b(?:steep learning curve|poorly designed|bad ux|terrible ui)\b", 3),
        (r"\b(?:complicado|dificil de usar|confuso|mal feito|interface ruim|poluido)\b", 2),
        (r"\b(?:curva de aprendizado|nao intuitivo)\b", 2),
    ],
    # Explicit request for functionality.
    "feature_request": [
        (r"\b(?:feature request|would be (?:great|nice|awesome|helpful) (?:if|to)|please add|it would help if)\b", 3),
        (r"\b(?:i'?d like|i would like) (?:to be able to|a way to|the ability to)\b", 2),
        (r"\b(?:support for|lacks|missing|no support for)\b", 1),
        (r"\b(?:sugestao|seria (?:otimo|bom|util) (?:se|ter)|poderia(m)? (?:adicionar|incluir)|falta suporte)\b", 2),
    ],
    # Time/throughput pain.
    "productivity": [
        (r"\b(?:waste|wasting|wasted|spend|spending|spent) (?:of )?(?:so much |a lot of |hours|days|weeks)\b", 2),
        (r"\b(?:takes? (?:hours|days|forever)|takes? too long|too slow|slow(?:s|ed)? (?:us|me) down)\b", 2),
        (r"\b(?:bottleneck|backlog|falls behind|can'?t keep up)\b", 2),
        (r"\b(?:perco|perdemos|gasto|gastamos) (?:horas|dias|semanas)\b", 2),
        (r"\b(?:demora (?:muito|horas|dias)|lento demais|muito lento|gargalo)\b", 2),
    ],
    # Explicit automation desire.
    "automation": [
        (r"\b(?:automat(?:e|ed|ing|ion)|script (?:it|to|that)|batch process|scheduled job)\b", 2),
        (r"\b(?:handled? automatically|without manual (?:work|intervention)|set and forget)\b", 2),
        (r"\b(?:automatizar|automacao|automatico|robô|robo)\b", 2),
    ],
    # Market structure gap.
    "market_gap": [
        (r"\b(?:monopoly|only (?:player|option|provider)|no competition|untapped)\b", 2),
        (r"\b(?:market (?:is )?(?:underserved|neglected)|nobody serves|ignored by)\b", 2),
        (r"\b(?:sem concorrente|mercado carente|ninguem atende|monopolio)\b", 2),
    ],
}

# Explicit willingness to pay. Tracked separately because it drives 15 points and
# an LLM is never allowed to infer it.
PAYMENT = [
    (r"\b(?:i|we)(?:'?d| would| will| am|'m)? (?:gladly |happily |definitely )?(?:pay|paid) (?:for|to)\b", 3),
    (r"\bwilling to pay\b", 3),
    (r"\b(?:take my money|shut up and take)\b", 3),
    (r"\b(?:happy to pay|would subscribe|pay for a subscription|budget for)\b", 2),
    (r"\b(?:eu )?pagaria\b", 3),
    (r"\b(?:disposto|disposta) a pagar\b", 3),
    (r"\b(?:pago (?:bem )?por|tenho orcamento|verba para)\b", 2),
]

AUDIENCES = {
    "Desenvolvedores": r"\b(?:developers?|programadores?|devops|engineers?|programacao|frontend|backend)\b",
    "Freelancers": r"\b(?:freelancers?|consultores?|consultants?|autonomos?)\b",
    "Criadores de conteudo": r"\b(?:content creators?|criadores?|youtubers?|podcasters?|streamers?)\b",
    "Suporte e atendimento": r"\b(?:customer support|atendimento|suporte|helpdesk|sac)\b",
    "Dados e analytics": r"\b(?:data engineers?|analysts?|analistas de dados|bi\b|etl)\b",
    "Financeiro e contabil": r"\b(?:accountants?|contadores?|finance|financial|bookkeep|faturamento)\b",
    "Pequenas empresas": r"\b(?:small business|smb|pme|loja|vendas|vendedores?|ecommerce)\b",
    "Marketing": r"\b(?:marketers?|marketing|seo|ads?|growth)\b",
    "Saude": r"\b(?:clinics?|clinicas?|health|medic[oa]s?|pacientes?)\b",
    "Educacao": r"\b(?:teachers?|professores?|escolas?|alunos?|educacao)\b",
}

COMPILED = {name: [(re.compile(p), w) for p, w in items] for name, items in SIGNALS.items()}
COMPILED["payment"] = [(re.compile(p), w) for p, w in PAYMENT]
AUDIENCE_RE = {name: re.compile(p) for name, p in AUDIENCES.items()}

# Which categories indicate a *business opportunity* worth surfacing.
DEMAND_CATEGORIES = {"unmet_need", "manual_work", "complaint", "expensive",
                     "feature_request", "productivity", "bad_experience"}

# Base category assigned to the resulting problem, used by the solution planner.
CATEGORY_WEIGHTS = {"unmet_need": 1.0, "manual_work": 0.95, "automation": 0.85,
                    "expensive": 0.8, "feature_request": 0.75, "bad_experience": 0.7,
                    "complaint": 0.7, "productivity": 0.65, "market_gap": 0.9}

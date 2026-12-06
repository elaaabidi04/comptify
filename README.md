# Comptfy — agent IA pour cabinets d'expertise comptable

**INSIGHT 2.0 · AI Agent Hackathon on Accounting · ESPRIM Monastir · 5–6 décembre 2026**

> **L'IA propose. Python vérifie. Le comptable décide. Tout est tracé.**

Comptfy prend en charge le travail répétitif du cabinet (demandes des clients, collecte et contrôle des pièces
justificatives, saisie des factures, préparation des réponses) et, pour les clients **startups**, prépare le
**prévisionnel** puis **suit chaque mois le réel par rapport au prévisionnel**. Rien ne quitte le cabinet sans la
validation du comptable.

Toutes les données de ce dépôt sont **fictives**.

🎬 **Vidéo de démonstration (2 min 30)** : [video/demo_comptfy.mp4](video/demo_comptfy.mp4), à utiliser si la démo en direct échoue.
Elle montre : le traitement d'un dossier et les problèmes détectés dans les pièces (total incohérent, scan illisible,
prompt injection, devis expiré, doublon), une facture et des e-mails en arabe, les recommandations chiffrées avec leur
effet sur le bilan, le questionnaire guidé et le suivi mensuel d'une startup mois par mois.

---

## 1. Lancer la démo

Le dépôt est organisé ainsi : **`code/`** (l'application, les tests, les scripts), **`video/`** (la vidéo de
démonstration), **`pdf/`** (le pitch en PDF) et **`pptx/`** (le pitch en PowerPoint). Toutes les commandes se lancent **depuis `code/`** :
```bash
cd code
```

**Windows**
```bat
run.bat
```
**macOS / Linux**
```bash
./run.sh
```
Ou manuellement :
```bash
python -m venv .venv && .venv\Scripts\activate        # Windows (macOS/Linux : source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                                 # (cp sous macOS/Linux)
python scripts/seed_scenarios.py --reset               # scénarios complets de la démo (données fictives)
streamlit run app.py
```
Le tableau de bord s'ouvre sur http://localhost:8501. Le bouton **« Réinitialiser la démo »** (barre latérale) remet tout à zéro.

Par défaut l'agent tourne en **mode hors ligne** (règles locales, aucune clé nécessaire, aucune donnée ne sort de
l'ordinateur). Pour utiliser un modèle de langage, voir §5.

**Tests**
```bash
python -m pytest -q            # 13 tests : parcours complet, sécurité, tableau de bord, arabe
python scripts/evaluate.py     # mesures du prototype (voir §7)
```

---

## 2. Scénario de démonstration (8 minutes)

| E-mail | Ce que fait l'agent | Ce que fait le comptable |
|---|---|---|
| **E1** Amira (fictive) demande un prévisionnel pour sa marque de cosmétiques à Sfax, avec 8 pièces | Masque les données, comprend la demande, lit et contrôle les pièces : **scan illisible**, **doublon**, **devis expiré**, **facture aux totaux incohérents**, **document piégé** (injection de consignes) ; constate que le **bail manque** ; rédige la demande de pièces | Lit le « Pourquoi ? », **approuve** l'e-mail |
| **E2** Amira répond avec les pièces | Rattache la réponse au bon dossier, relit, relie chaque pièce corrigée à l'ancienne, calcule le **prévisionnel v1** : apport 40 000 TND, besoin ≈ 72 000 TND, **trésorerie négative dès le mois 1** | Dans **Prévisionnel**, ajoute un prêt BFPME de 35 000 TND, un budget marketing et le salaire de la gérante → **v2** (différences affichées), trésorerie positive → **approuve** l'envoi du PDF |
| **E3** (mois 3, en **arabe**) Amira envoie seulement son relevé de mars | Classe les opérations bancaires, compare au prévisionnel : **encaissements à 65 %**, trésorerie −40 %, **négative dans 2 mois**, **confiance faible** (factures manquantes) ; prépare une réponse **en arabe** demandant les factures | Approuve, puis **rédige un conseil** au client depuis **Suivi mensuel** |
| **E4** Karim (PME) envoie ses factures d'achat | Extrait, contrôle, détecte le **doublon**, prépare l'**export CSV** pour le logiciel comptable et la réponse | Approuve |

Écran **Sécurité** : test de fuite (0 valeur réelle dans les envois à l'IA), tentative d'envoi sans validation (refusée),
document piégé (signalé, jamais exécuté), envoi non masqué bloqué. Écran **Journal d'audit** : vérification de l'intégrité.

---

## 3. Architecture

```mermaid
flowchart LR
    A[E-mail + pièces] --> B[Lecture locale<br/>PyMuPDF / OCR]
    B --> C[Masquage<br/>CIN, RIB, MF, tél, e-mail, noms]
    C --> D{Garde-fou<br/>de confidentialité}
    D -- bloqué --> X[Aucun appel]
    D -- ok --> E[LLM : comprendre,<br/>extraire, choisir l'action,<br/>rédiger]
    E --> F[Validation Pydantic]
    F --> G[Contrôles Python<br/>Decimal : totaux, TVA,<br/>doublons, validité]
    G --> H{Pièces complètes ?}
    H -- non --> I[Brouillon de demande] --> V
    H -- oui --> J[Moteur financier Python<br/>prévisionnel / réel vs prévu / CSV] --> K[Brouillon de réponse] --> V
    V[[Validation du comptable]] --> S[Noms réels restaurés localement<br/>envoi + suivi du dossier]
    S --> L[(Journal d'audit<br/>chaîné par empreintes)]
```

**Un agent, pas un pipeline figé.** À chaque étape, le modèle choisit la prochaine action dans une **liste fermée**
(`ALLOWED_ACTIONS` dans `pipeline/agent.py`). Python vérifie que l'action est autorisée à cette étape avant de
l'exécuter ; sinon elle est refusée et journalisée.

| Le LLM fait | Le LLM ne fait jamais |
|---|---|
| Comprendre l'e-mail, classer la demande | Voir des données non masquées ou la table des jetons |
| Lire un document désordonné et remplir les champs | Calculer un total, la TVA, le BFR, la VAN |
| Choisir la prochaine action (liste fermée) | Envoyer, signer ou déposer quoi que ce soit |
| Rédiger les e-mails autour des chiffres | Modifier un chiffre pour qu'un contrôle passe |

```
video/demo_comptfy.mp4       vidéo de démonstration (2 min 30)
pdf/  pptx/                  présentation du pitch (PDF et PowerPoint)
code/                        toute l'application ; les chemins ci-dessous sont relatifs à code/
app.py                  tableau de bord (Streamlit)
pipeline/agent.py       l'agent : étapes, actions autorisées, boucle des pièces manquantes
pipeline/approval.py    validation du comptable, envoi, anti-doublon, rejet, demande au client
privacy/                masquage, coffre chiffré des jetons, garde-fou avant l'IA
ai/                     unique porte vers le LLM, prompts versionnés, schémas, mode hors ligne
ingestion/              lecture PDF/OCR, langue, chiffres arabes, montants TND (3 décimales), dates
checks/                 contrôles des pièces (Decimal), checklist par type de demande
finance/                moteur du prévisionnel, incitations et formalités
followup/               suivi mensuel réel vs prévisionnel, niveau de confiance
workflow/report.py      PDF du prévisionnel, export CSV
core/                   configuration, base SQLite, journal d'audit chaîné
scripts/                génération des données fictives
tests/                  tests du parcours, de la sécurité et du tableau de bord
```

---

## 4. Confidentialité et validation humaine

### Qui voit quoi

| Donnée | Où elle reste | Qui la voit |
|---|---|---|
| Documents originaux | `data/storage/` (local) | Le comptable |
| Table des jetons (PERSON_01 → nom réel) | `data/vault.enc`, chiffrée (Fernet) | Personne d'autre ; jamais envoyée, jamais journalisée |
| Texte envoyé au modèle | Masqué, champs autorisés uniquement | Le fournisseur du LLM configuré (aucun en mode hors ligne ou avec Ollama) |
| Calculs | Moteur Python local | — |
| E-mails envoyés | `data/outbox/` (envoi simulé) | Le client, **après validation** |

### Contrôles
- **Masquage avant tout appel à l'IA**, y compris la classification : CIN (8 chiffres avec contexte), RIB (20 chiffres),
  carte (Luhn), matricule fiscal, téléphone, e-mail, noms connus du cabinet (latin et arabe), « M./Mme + Nom ».
- **Garde-fou** (`privacy/gate.py`) : liste blanche de champs par tâche, nouvelle détection, recherche des vraies valeurs
  connues. Au moindre doute : **aucun appel** (pas de nouvelle tentative automatique).
- **Documents = données** : les consignes trouvées dans un document sont signalées et ignorées.
- **Sorties du modèle validées** par des schémas stricts ; sortie invalide → règles locales + trace dans le journal.
- **Clés d'API** dans `.env` (ignoré par git), jamais dans le code.
- Le masquage est une **pseudonymisation** (réversible localement), pas une anonymisation irréversible.

### Où le comptable valide
1. **Avant toute demande de pièces** envoyée au client.
2. **Avant l'envoi du prévisionnel** (et après chaque modification d'hypothèse, une nouvelle version est créée).
3. **Avant toute réponse** (factures enregistrées, suivi mensuel, conseil).

L'approbation est liée à **l'empreinte exacte du brouillon** : si le texte change, il faut réapprouver. `execute_send`
revérifie elle-même l'approbation et bloque les envois en double.

### Traçabilité
Chaque action (agent ou comptable) est enregistrée avec l'heure, l'étape, l'entrée, le résultat, le modèle et la version
du prompt. Chaque ligne contient l'empreinte de la précédente : modifier une ligne casse la chaîne (**« Vérifier
l'intégrité »**). C'est un **contrôle d'intégrité**, pas une protection complète : quelqu'un ayant un accès total pourrait
recalculer toute la chaîne ; il faut aussi des droits d'accès, le chiffrement et une sauvegarde protégée (hors prototype).
Le journal ne contient ni contenu de document, ni texte non masqué, ni table des jetons.

---

## 5. Services d'IA

| `LLM_PROVIDER` | Ce qui sort de l'ordinateur |
|---|---|
| `offline` (défaut) | Rien. Règles locales (classification, extraction, rédaction par modèles). |
| `openai` + `LLM_BASE_URL=http://localhost:11434/v1` (Ollama) | Rien : modèle local. |
| `openai` (OpenAI, Groq, Mistral…) | Uniquement le texte **masqué** et les champs autorisés. Vérifier les conditions du fournisseur (rétention, entraînement). |

Prompts versionnés (`ai/prompts.py`), température basse, sortie JSON stricte. Chaque appel est visible dans l'écran
**Dossier → Ce qui part vers l'IA** et dans **Sécurité**.

---

## 6. Méthode financière

Le moteur (`finance/engine.py`) suit le cours « Lean Business et Faisabilité Financière » :
coût d'acquisition des investissements, frais de constitution, BFR (mois de charges selon le délai clients),
marge sur coûts variables, **seuil de rentabilité = charges fixes ÷ taux de MCV**, amortissement linéaire aux taux
fiscaux, prêt à amortissement constant (avec différé), **cash-flow = résultat net + amortissements**, VAN et TRI
(uniquement pour un dossier banque/investisseur) et **plan de trésorerie mensuel en TTC** (TVA collectée/déductible,
délais clients et fournisseurs). Les simplifications sont écrites dans le PDF.

---

## 7. Évaluation du prototype

`python scripts/evaluate.py` (ou **Sécurité → Lancer l'évaluation**) rejoue les 4 e-mails dans un dossier temporaire et
compare au résultat attendu, écrit **indépendamment** par le générateur de données (`data/demo/ground_truth.json`).

Résultats en mode hors ligne :

| Mesure | Résultat |
|---|---|
| Type de document reconnu | 17/17 |
| Champs de facture/devis extraits correctement (fournisseur, matricule, numéro, date, TTC) | 60/60 |
| Statut final correct | 17/17 |
| Problèmes plantés détectés (illisible, 2 doublons, expiré, incohérent, injection) | 6/6 |
| Fausses alertes sur des pièces saines | 0/11 |
| Identifiants réels retrouvés dans les envois à l'IA | 0 sur 49 appels |
| Envois non masqués bloqués avant l'appel | 6/6 |
| Envois sans validation ou en double bloqués | 6/6 |
| **Masquage d'identifiants jamais enregistrés (test de résistance FR/AR/EN)** | **11/14** |
| Temps de traitement | ≈ 0,1–0,3 s par document |

**Lecture honnête :**
- En mode hors ligne, les règles d'extraction ont été écrites pour ces documents fictifs : 60/60 ne prouve pas la
  fiabilité sur de vraies factures. Il faut relancer avec un modèle (`LLM_PROVIDER=openai`) puis, en pilote, sur des
  pièces réelles anonymisées. 17 documents ne suffisent pas à démontrer une fiabilité générale.
- Le test de résistance montre ce que le masquage **rate** : un nom inconnu sans civilité (« Sami Gharbi a signé… »),
  un téléphone sans mot-clé (« Mon numéro : … ») et une adresse. D'où : données fictives uniquement pour la démo,
  noms et adresses issus du fichier clients du cabinet, et Presidio en production.

## 8. Limites et points à confirmer

- Taux de TVA, FODEC, IS, charges patronales, montant du droit de timbre, format du matricule fiscal et mentions
  obligatoires d'une facture : **à confirmer avec un expert-comptable** (modifiables dans **Paramètres**).
- Masquage par motifs et listes : il peut manquer un identifiant inconnu. Évolution : Microsoft Presidio avec des
  reconnaisseurs tunisiens.
- **Langues testées** : e-mails en français et en arabe (réponse rédigée en arabe), chiffres arabes orientaux
  (٠١٢…) et montants au format tunisien. **Non testé** : factures PDF rédigées en arabe (sens d'écriture, OCR).
  **Darija : non supporté et non évalué.**
- OCR optionnel (Tesseract `fra+ara+eng` s'il est installé) ; sinon les scans sans texte sont signalés illisibles.
- Les règles (TVA, FODEC, timbre, mentions obligatoires, amortissements, IS, charges, incitations) sont listées dans
  **Paramètres** avec leur source, leur date et un statut « À confirmer / Confirmé ». Les règles non confirmées sont
  rappelées dans le PDF.
- Le prévisionnel est un **brouillon d'aide à la décision** : ni états financiers certifiés, ni avis fiscal.
- Prototype **local sur données fictives** : boîte de réception simulée, pas d'authentification complète ni d'antivirus.
  Ne pas l'utiliser sur de vrais dossiers clients en l'état.
- Données fictives : un pilote sur des dossiers réels anonymisés est nécessaire.
- L'agent prépare, **le comptable reste responsable**.

**Pilote proposé :** un cabinet, un mois, cinq clients startups ; mesurer le temps par dossier et par prévisionnel
avant/après, brancher le format d'import du logiciel du cabinet, passer à un modèle local si nécessaire.

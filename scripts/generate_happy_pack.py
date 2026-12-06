"""Seeder: two FICTITIOUS startup files where every document is correct, to see the full output of the agent.

A. Studio Lina SUARL (création)  → plan → all checks OK → no request to the client → forecast + projected balance sheet
B. TechnoBox SUARL (mois d'activité) → purchases + SALES invoices + bank statement → journals, trial balance,
   VAT pre-return, bank reconciliation
Run:  python scripts/generate_happy_pack.py [output_folder]        (default: data/fichiers_test_complets)
"""
from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import generate_demo_data as g  # noqa: E402
from core.config import DATA_DIR  # noqa: E402

EMAIL_A = """Objet : Étude prévisionnelle et bilan prévisionnel — studio de design à Monastir

Bonjour,

Je lance Studio Lina SUARL, un studio de design graphique à Monastir, avec un démarrage prévu le 1er février 2027.
Mon budget (apport personnel) est de 30 000 TND. Je prévois environ 40 commandes par mois une fois lancé, à un prix moyen de 350 TND HT.
Le coût des fournitures et sous-traitances représente environ 10 % du prix. Mes clients paient à 30 jours.
Nous serons 2 employés (environ 1 200 TND brut chacun).

Pouvez-vous préparer mon étude prévisionnelle avec un bilan prévisionnel, pour une demande de prêt BFPME ?
Les devis, le bail et mon relevé bancaire sont en pièces jointes.

Cordialement,
Lina Haddad
"""

EMAIL_B = """Objet : Factures de novembre pour la saisie

Bonjour,

Voici mes factures d'achat et de vente de novembre 2026 ainsi que l'extrait de compte du mois,
pour la saisie comptable et la déclaration de TVA.

Cordialement,
Nour Ben Amor — TechnoBox SUARL
"""

README = """Dossiers de test COMPLETS (toutes les pièces sont correctes) — données fictives

A_creation_studio_lina  (nouveau client : Lina Haddad · lina.haddad@example.tn · société « Studio Lina SUARL » · type Startup)
  Coller email_A.txt, déposer les 5 PDF.
  Attendu : plan « Dossier de création » → 5 pièces OK → rien à demander au client →
  prévisionnel calculé → documents : dossier complet, plan de financement, compte de résultat,
  plan de trésorerie, BILAN PRÉVISIONNEL (coché d'office car demandé dans l'e-mail).

B_saisie_novembre_technobox  (nouveau client : Nour Ben Amor · nour.benamor@example.tn · société « TechnoBox SUARL »)
  Coller email_B.txt, déposer les 7 PDF.
  Attendu : plan « Saisie comptable du mois » → 3 factures d'achat + 3 factures de VENTE (émises par TechnoBox,
  reconnues grâce au nom de la société) + extrait bancaire → documents :
  journal des achats, journal des ventes, journal de banque, balance, pré-déclaration de TVA,
  rapprochement bancaire, récapitulatif pour le client.
  À montrer : le virement des salaires et les frais bancaires n'ont pas de facture → compte d'attente 471 :
  le comptable remplace 471 par le bon compte dans le tableau, enregistre, et le PDF est refait.
  La facture FV-2026-033 et la facture d'impression ne sont pas encore payées → « en attente » au rapprochement.

Important : renseigner le champ « Société » du formulaire, c'est lui qui permet de reconnaître les factures de vente.
"""


def main(out: Path):
    a, b = out / "A_creation_studio_lina", out / "B_saisie_novembre_technobox"
    a.mkdir(parents=True, exist_ok=True)
    b.mkdir(parents=True, exist_ok=True)
    # ---------- A. creation, everything correct
    lina = ["Client : Studio Lina SUARL (en création) — Lina Haddad", "MF client : en cours d'attribution"]
    infopro = {"name": "InfoPro Monastir", "mf": "2233445B/A/M/000", "address": "Avenue Habib Bourguiba, Monastir", "phone": "73 445 210"}
    mobil = {"name": "Mobilier Design Sahel", "mf": "3344556C/A/M/000", "address": "Route de Sousse, Monastir", "phone": "73 512 870"}
    deco = {"name": "Sahel Déco Aménagement", "mf": "4455667D/A/M/000", "address": "Zone industrielle, Monastir", "phone": "73 600 330"}
    g.invoice(a / "devis_informatique.pdf", "devis", infopro, "IP-2026-118", "25/11/2026", lina,
              [("Ordinateur graphiste 27 pouces", 1, 4200, 19), ("Tablette graphique", 1, 950, 19),
               ("Logiciels de création (licence)", 2, 600, 19)], validity="25/02/2027")
    g.invoice(a / "devis_mobilier.pdf", "devis", mobil, "MDS-772", "26/11/2026", lina,
              [("Bureau de travail", 3, 450, 19), ("Chaise ergonomique", 3, 320, 19), ("Armoire de rangement", 1, 380, 19)],
              validity="26/02/2027")
    g.invoice(a / "facture_amenagement.pdf", "facture", deco, "SDA-2026-090", "28/11/2026", lina,
              [("Peinture et aménagement du studio", 1, 2800, 19)])
    g.bank_statement(a / "releve_apport.pdf", "Lina Haddad", "08 501 0001234567890 12", "01/11/2026 - 30/11/2026",
                     Decimal("10000"), [("10/11/2026", "VERSEMENT APPORT", None, 20000)])
    g._page(a / "contrat_bail.pdf", [
        "##Contrat de bail commercial", "Bailleur : Immobilière Monastir Démo SARL",
        "Preneur : Studio Lina SUARL, représentée par Lina Haddad", "Local : Rue de la Corniche, Monastir — 60 m²",
        "Loyer mensuel HT : 900,000 TND", "Date d'effet : 01/02/2027", "Durée : 3 ans", "Dépôt de garantie : 1 800,000 TND",
        "", "Document fictif généré pour tester Comptfy."], "CONTRAT DE BAIL", color="#6a1b9a")
    (a / "email_A.txt").write_text(EMAIL_A, encoding="utf-8")

    # ---------- B. a month of activity, everything correct
    tb = {"name": "TechnoBox SUARL", "mf": "7654321T/A/M/000", "address": "Rue Ibn Khaldoun, Sousse", "phone": "73 100 200"}
    me = ["Client : TechnoBox SUARL — Nour Ben Amor", "MF client : 7654321T/A/M/000"]
    cloud = {"name": "Cloud Tunisie Hébergement", "mf": "5566778E/A/M/000", "address": "Les Berges du Lac, Tunis", "phone": "71 860 400"}
    fourn = {"name": "Bureau Plus Sousse", "mf": "6677889F/A/M/000", "address": "Avenue de la Liberté, Sousse", "phone": "73 225 140"}
    impr = {"name": "Atelier Impression Sahel", "mf": "7788990G/A/M/000", "address": "Route de Monastir, Sousse", "phone": "73 330 950"}
    t1 = g.invoice(b / "achat_hebergement.pdf", "facture", cloud, "CTH-11-2026-044", "03/11/2026", me,
                   [("Hébergement serveur (novembre)", 1, 350, 19)])
    t2 = g.invoice(b / "achat_fournitures.pdf", "facture", fourn, "BPS-5521", "08/11/2026", me,
                   [("Papier et fournitures de bureau", 1, 120, 19)])
    g.invoice(b / "achat_impression.pdf", "facture", impr, "AIS-338", "20/11/2026", me,
              [("Impression de flyers", 1000, Decimal("0.48"), 19)])
    sales = [("FV-2026-031", "02/11/2026", "Pharmacie El Amen", "1112223P/A/M/000", "Développement du site web", 2500),
             ("FV-2026-032", "05/11/2026", "Clinique Les Oliviers", "2223334Q/A/M/000", "Maintenance mensuelle", 800),
             ("FV-2026-033", "25/11/2026", "Boutique Rayhane", "3334445R/A/M/000", "Application mobile (acompte)", 1500)]
    ttc = {}
    for num, date, cli, mf, label, amount in sales:
        ttc[num] = g.invoice(b / f"vente_{num}.pdf", "facture", tb, num, date, [f"Client : {cli}", f"MF client : {mf}"],
                             [(label, 1, amount, 19)])
    g.bank_statement(b / "extrait_compte_novembre.pdf", "TechnoBox SUARL", "10 202 0007654321098 33", "01/11/2026 - 30/11/2026",
                     Decimal("8000"), [("06/11/2026", "VIR RECU PHARMACIE EL AMEN", None, ttc["FV-2026-031"]),
                                       ("10/11/2026", "PRLV CLOUD TUNISIE", t1, None),
                                       ("15/11/2026", "VIR SALAIRES NOVEMBRE", 2400, None),
                                       ("18/11/2026", "VIR RECU CLINIQUE OLIVIERS", None, ttc["FV-2026-032"]),
                                       ("22/11/2026", "CHEQUE BUREAU PLUS", t2, None),
                                       ("30/11/2026", "FRAIS DE TENUE DE COMPTE", Decimal("12.5"), None)])
    (b / "email_B.txt").write_text(EMAIL_B, encoding="utf-8")
    (out / "LISEZMOI.txt").write_text(README, encoding="utf-8")
    print(f"Dossiers complets écrits dans {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR / "fichiers_test_complets")

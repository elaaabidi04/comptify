"""A second set of FICTITIOUS documents to try the agent yourself, through "Nouveau dossier" in the inbox.

Client: Yasmine Trabelsi (fictitious), opening a café in Sousse. Every name, ID and amount is invented.
Run:  python scripts/generate_test_pack.py [output_folder]      (default: data/test_pack)

Folder 1_envoi_initial: the first email's attachments, with planted problems
Folder 2_reponse_client: the client's answer with the missing/corrected documents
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

EMAIL_1 = """Objet : Demande d'étude prévisionnelle — café à Sousse

Bonjour,

Je souhaite ouvrir un café à Sousse avec un démarrage prévu le 1er mars 2027. Mon budget (apport personnel) est de 35 000 TND. Je prévois de vendre environ 3 000 consommations par mois une fois lancé, à un prix moyen de 4,500 TND HT. Le coût des matières représente environ 35 % du prix. Mes clients paient comptant.

Nous serons 3 employés (environ 1 000 TND brut chacun).

Pouvez-vous préparer mon étude prévisionnelle pour une demande de prêt BFPME ? Les devis sont en pièces jointes.

Cordialement,
Yasmine Trabelsi
Tél : 55 214 908
"""

EMAIL_2 = """Objet : RE: Documents nécessaires pour votre dossier

Bonjour,

Voici le contrat de bail, le devis de caisse actualisé, la pro forma de vaisselle corrigée, la facture d'aménagement avec le matricule fiscal et le devis de mobilier corrigé.

Cordialement,
Yasmine
"""

PLANTED = """Problèmes plantés dans 1_envoi_initial (ce que l'agent doit trouver) :

- devis_machine_espresso.pdf ............ OK (avec FODEC)
- devis_machine_espresso_copie.pdf ...... DOUBLON (même fournisseur, même numéro)
- devis_mobilier_terrasse.pdf ........... ANOMALIE : taux de TVA de 18 % (non reconnu)
- facture_amenagement.pdf ............... ANOMALIE : matricule fiscal du fournisseur absent
- proforma_vaisselle.pdf ................ INCOHÉRENT : une ligne mal calculée (2 × 180 = 460 ?)
- devis_caisse_tactile.pdf .............. EXPIRÉ : validité dépassée (15/11/2026)
- releve_bancaire_octobre.pdf ........... OK (apport de 35 000 TND)
- contrat de bail ....................... MANQUANT

Attendu : l'agent prépare une demande au client (bail, devis de caisse actualisé, pro forma corrigée),
signale les anomalies au comptable, et attend votre validation avant tout envoi.
Ensuite, déposez le contenu de 2_reponse_client pour le même client : le dossier reprend et le
prévisionnel est calculé.

Comment tester : Inbox → « Nouveau dossier » → Nouveau client (Yasmine Trabelsi, type Startup) →
collez email_1_demande.txt → déposez les 7 PDF de 1_envoi_initial → « Envoyer au cabinet et lancer l'agent ».
Les dates de validité sont comparées à la date du jour (la date simulée de la démo est remise à zéro).
"""


def main(out: Path):
    first, second = out / "1_envoi_initial", out / "2_reponse_client"
    first.mkdir(parents=True, exist_ok=True)
    second.mkdir(parents=True, exist_ok=True)
    client = ["Client : Café Yasmine SUARL (en création) — Yasmine Trabelsi", "MF client : en cours d'attribution"]
    barista = {"name": "Barista Équipements Tunis", "mf": "8765432K/A/M/000", "address": "Rue du Lac Biwa, Tunis", "phone": "71 960 300"}
    terrasse = {"name": "Terrasse et Jardin Sahel", "mf": "9876543L/A/M/000", "address": "Route de la Corniche, Sousse", "phone": "73 226 410"}
    amenag = {"name": "Aménagement Pro Sousse", "mf": "", "address": "Zone industrielle, Sousse", "phone": "73 300 125"}
    amenag_ok = dict(amenag, mf="2468024N/A/M/000")
    vaiss = {"name": "Vaisselle et Co", "mf": "1357913M/A/M/000", "address": "Avenue de la République, Monastir", "phone": "73 461 222"}
    caisse = {"name": "Caisse Smart Tunisie", "mf": "3692581P/A/M/000", "address": "Rue de Marseille, Tunis", "phone": "71 334 870"}

    espresso = [("Machine espresso 2 groupes", 1, 12500, 19), ("Moulin à café professionnel", 1, 1850, 19),
                ("Réfrigérateur vitrine", 1, 2900, 19)]
    g.invoice(first / "devis_machine_espresso.pdf", "devis", barista, "BE-2026-311", "20/11/2026", client, espresso,
              fodec=True, validity="28/02/2027")
    g.invoice(first / "devis_machine_espresso_copie.pdf", "devis", barista, "BE-2026-311", "20/11/2026", client, espresso,
              fodec=True, validity="28/02/2027")
    g.invoice(first / "devis_mobilier_terrasse.pdf", "devis", terrasse, "TJ-0912", "22/11/2026", client,
              [("Table de terrasse", 10, 280, 18), ("Chaise de terrasse", 40, 65, 18), ("Parasol", 4, 390, 18)],
              validity="22/01/2027")
    g.invoice(first / "facture_amenagement.pdf", "facture", amenag, "AP-7781", "25/11/2026", client,
              [("Travaux d'aménagement du comptoir", 1, 6800, 19), ("Peinture et finitions", 1, 1450, 19)])
    vaisselle = [("Tasses expresso (lot de 50)", 2, 180, 19), ("Verres (lot de 48)", 3, 96, 19), ("Plateaux de service", 10, 22, 19)]
    g.invoice(first / "proforma_vaisselle.pdf", "proforma", vaiss, "VC-5520", "26/11/2026", client, vaisselle,
              validity="26/12/2026", wrong_amounts={0: Decimal("460")})
    pos = [("Écran tactile de caisse", 1, 1650, 19), ("Logiciel de caisse (licence)", 1, 900, 19), ("Imprimante tickets", 1, 420, 19)]
    g.invoice(first / "devis_caisse_tactile.pdf", "devis", caisse, "CS-1408", "01/09/2026", client, pos, validity="15/11/2026")
    g.bank_statement(first / "releve_bancaire_octobre.pdf", "Yasmine Trabelsi", "11 302 0987654321098 76",
                     "01/10/2026 - 31/10/2026", Decimal("21000"),
                     [("04/10/2026", "VERSEMENT ESPECES", None, 9000), ("18/10/2026", "VIR RECU EPARGNE", None, 5200),
                      ("27/10/2026", "PRELEVEMENT FRAIS TENUE", 200, None)])

    g._page(second / "contrat_bail_sousse.pdf", [
        "##Contrat de bail commercial",
        "Bailleur : Immobilière Sahel Démo SARL",
        "Preneur : Café Yasmine SUARL, représentée par Yasmine Trabelsi",
        "Local : Boulevard du 14 Janvier, Sousse — local commercial de 95 m²",
        "Loyer mensuel HT : 1 500,000 TND",
        "Date d'effet : 01/03/2027",
        "Durée : 3 ans",
        "Dépôt de garantie : 3 000,000 TND",
        "", "Document fictif généré pour tester Comptfy."], "CONTRAT DE BAIL", color="#6a1b9a")
    g.invoice(second / "devis_caisse_actualise.pdf", "devis", caisse, "CS-1772", "02/12/2026", client, pos, validity="02/02/2027")
    g.invoice(second / "proforma_vaisselle_corrigee.pdf", "proforma", vaiss, "VC-5520-R", "03/12/2026", client, vaisselle,
              validity="03/02/2027")
    g.invoice(second / "facture_amenagement_corrigee.pdf", "facture", amenag_ok, "AP-7781-R", "03/12/2026", client,
              [("Travaux d'aménagement du comptoir", 1, 6800, 19), ("Peinture et finitions", 1, 1450, 19)])
    g.invoice(second / "devis_mobilier_terrasse_corrige.pdf", "devis", terrasse, "TJ-0912-R", "03/12/2026", client,
              [("Table de terrasse", 10, 280, 19), ("Chaise de terrasse", 40, 65, 19), ("Parasol", 4, 390, 19)],
              validity="03/02/2027")

    (out / "email_1_demande.txt").write_text(EMAIL_1, encoding="utf-8")
    (out / "email_2_reponse.txt").write_text(EMAIL_2, encoding="utf-8")
    (out / "LISEZMOI_problemes_plantes.txt").write_text(PLANTED, encoding="utf-8")
    print(f"Test pack written to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else DATA_DIR / "test_pack")

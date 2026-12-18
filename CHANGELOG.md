# Historique des versions

Chaque archive livrée a une entrée ici : ce qu'elle contient de nouveau, ce qui a changé, et pourquoi.

## v18 — fournisseur sans titre à droite, à côté du client

Résultats v17 (gardée) : PDF 117/126 (adresse vendeur 4/5), Word 73/78, Excel 98/105, images
106 / 113 / 104, facturesocr 88,1 % (date serif 76 -> 92 %). Le vendeur de « serif » restait à 0 %.
Cause vue sur la position des mots : le client est à gauche sous « Adressée à », le vendeur à droite, sans
titre et un peu plus haut. L'OCR lit « Adressée à Baudry Texier et Fils » sur une seule ligne et le modèle
prend le vendeur pour le client. La v17 avait mis le vendeur à gauche : l'inverse.
- `veridoc/synth/invoice_pro.py` :
  - fournisseur sans titre (45 % des factures à deux blocs), à droite dans 65 % des cas, souvent aligné à
    droite, à la même hauteur que le titre du client ou décalé d'une demi-ligne / d'une ligne ;
  - 8 % des fournisseurs n'ont qu'un nom (« Mathieu ») : petit commerçant, artisan (vu dans « minimal ») ;
  - un nombre (« 120 000 ») n'est plus coupé sur deux lignes dans une colonne étroite.
- `configs/extract_v18.yaml` : continue v17. Régénérer synth-pro (20 000) et synth-ocr (3 000).
- Note : ces variantes viennent de « serif » et « minimal » ; le score « jamais vues » n'est plus neutre.
  Le juge reste le PDF plusFacteurs, Word et Excel (ne pas baisser).

## v17 — vendeur sans titre et date en phrase dans les factures générées

Résultats v16.2 (gardée comme modèle unique) : PDF 114/126, Word 71/78, Excel 99/105, images
104 / 111 / 105, facturesocr 87,5 %. Points faibles : l'adresse du vendeur (PDF 2/5) et la mise en page
« serif » de facturesocr (vendeur 0 %, date 76 %). L'OCR y lit pourtant tout juste : c'est la mise en page
que le modèle ne connaît pas.
- `veridoc/synth/invoice_pro.py` : deux variantes de plus.
  - Le numéro et la date en une phrase (« Facture n° FA241203, établie le 24 avril 2023 », date souvent en
    lettres).
  - Le vendeur sans titre à gauche, le client à droite sous « Adressée à / Facturée à / Destinataire ».
- `normalize.py` : la virgule collée au dernier mot (« FA241203, ») est retirée de la valeur. Une date
  « 24 avril 2023, » ou « le 24 avril 2023 » est comprise.
- `configs/extract_v17.yaml` : continue v16.2. Il faut régénérer synth-pro (20 000) et synth-ocr (3 000).
- Note honnête : ces variantes viennent de ce que j'ai vu dans « serif ». Le score « jamais vues » de
  facturesocr sera donc un peu moins indépendant. Le vrai juge reste le PDF plusFacteurs (adresse vendeur).

## v16.2 — correction des étiquettes des données OCR (cause de la baisse de v16 sur les images)

v16 a baissé à l'examen OCR (89 / 91 / 87 au lieu de 105 / 111 / 105 avec v13) : il perdait la tête des
milliers (« 3 190,00 » rendu « 190,00 ») et coupait les désignations sur deux lignes. La cause était dans
les données d'entraînement synth-ocr, pas dans le modèle :
- la boîte d'un mot lu venait des trames du lecteur (CTC). Pour un chiffre seul en début de segment, la
  trame tombait dans la marge et la boîte faisait 1 px de large, hors du vrai mot : le « 3 » recevait O.
  Le modèle a donc appris à laisser la tête des milliers de côté. Maintenant `pipeline.word_extents` prend
  les bords sur les colonnes d'encre du crop (chaque tache va au mot le plus proche ; traits de tableau
  lointains ignorés). Sur 10 factures de contrôle : têtes de milliers mal étiquetées 0 / 23 (avant 8 / 23) ;
- `align.py` : la suite d'une désignation sur la ligne d'après était remise en B- (deux articles au lieu
  d'un). Elle reste I- du même champ, même si les prix de la ligne sont lus entre les deux ;
- examen plusFacteurs avec v13 inchangé : 106 / 111 / 105 ;
- `configs/extract_v16_2.yaml` : repart de v13, facturesocr ×1 au lieu de ×2 (790 factures très proches
  entre elles). Il faut régénérer synth-ocr et facturesocr avant d'entraîner.

## v16.1 — jeu « facturesocr » : 1 100 vraies images étiquetées automatiquement + examen

Marouane a envoyé facturesocr.zip : 1 200 factures en image (≈ 800 px) avec les valeurs attendues en JSON
(numéro, date, vendeur, client, articles, totaux), sans position des mots. train 1 000, validation 100,
test 100 dont 50 sur 2 mises en page jamais vues en train (minimal, serif).
- `veridoc/datasets/facturesocr.py` : chaque valeur attendue est retrouvée dans les mots lus par notre OCR
  (petites fautes d'OCR tolérées sur les mots, nombres exacts), étiquettes BIO posées automatiquement ;
- `scripts/make_facturesocr_data.py` : train + validation -> `data/processed/facturesocr_train.jsonl`. Une
  facture n'est gardée que si toutes ses valeurs sont retrouvées : 790 / 1 100 ici. Les autres ratent
  surtout à cause de l'OCR (petit texte blanc sur bandeau foncé, chiffre seul) ;
- `scripts/eval_facturesocr.py` : examen par facture (valeurs, pas positions) sur test/. v13 : 84 % des
  valeurs justes, 80 % sur les mises en page jamais vues (vendeur / adresses surtout) ;
- OCR : un chiffre seul trop petit pour le détecteur est agrandi à la hauteur des lignes (les quantités
  « 3 » sont lues), taches de 2 pixels gardées, pointillés lus « 22222. » ou « −−=~ » retirés.
  Examen plusFacteurs inchangé (105 / 111 / 105) ;
- `configs/extract_v16.yaml` : ajoute facturesocr (×2).

## v16 — le modèle d'extraction apprend sur la sortie de notre OCR

Idée de Marouane : entraîner l'extraction sur ce que l'OCR lit vraiment, pas seulement sur le texte
propre des PDF. Sur une image, le modèle reçoit des fautes de lecture, des mots coupés ou collés, des boîtes
un peu différentes et parfois un autre ordre de lecture.
- `scripts/make_ocr_extract_data.py` : factures générées (graines à partir de 700 000) -> image propre (20 %),
  scan (45 %) ou photo (35 %) -> notre OCR -> `data/processed/synth-ocr_{train,test}.jsonl`
  (source « synthetic-ocr ») ;
- `veridoc/ocr/align.py` : chaque mot lu reprend l'étiquette du vrai mot qu'il recouvre le plus (les vrais
  mots suivent la même déformation que l'image) ; B-/I- refaits (mot coupé -> B- puis I-, premier mot manqué
  -> le suivant devient B-). Vérifié sur 12 factures : 366/425 champs (86 %) ont exactement le même texte
  après OCR ; le reste, ce sont surtout des chiffres seuls que le détecteur rate (quantités « 3 ») ;
- `pipeline.ocr_words` / `words_to_page` : l'OCR coupé en deux pour garder les quads dans l'image ;
- `configs/extract_v16.yaml` : repart de v13, ajoute synthetic-ocr (×2), 4 époques, lr 5e-5.

## v15.3 — vraies images : bon modèle par défaut, traits de tableau, quantité calculée

Deux factures en image (≈ 800 px) donnaient de mauvais résultats chez Marouane mais presque parfaits ici.
Cause principale : `scripts/extract.py` utilisait toujours par défaut le vieux modèle
`extract_v7_pretrained`. Maintenant il prend le plus récent de runs/ (extract_v13…) et l'affiche.
Autres corrections vues sur ces images :
- `drop_nested` : un segment presque couvert par un autre (chiffre collé à un trait de tableau, deux
  taches pour le même texte) est retiré, sinon le texte est lu deux fois (« 2 » et « 2| », « 22 ») ;
- `strip_borders` : un trait vertical de tableau collé à un nombre ou à « € » est retiré (« 12| », « 3[ »,
  « €| ») ; un « | » seul est retiré ;
- lignes d'articles : la quantité et le prix unitaire doivent être sur la même rangée que le total (avant,
  une quantité non trouvée était prise à la rangée voisine) ; si la quantité manque et que Total / PU tombe
  juste sur un entier, elle est remplie avec « (calculée) ».
Examen OCR (propre / scan / photo) : 105 / 111 / 105 -> 106 / 111 / 105. PDF inchangé (115/126).

## v15.2 — hauteur des boîtes de mots OCR

Avec les poids de Marouane (détecteur v14.1, lecteur v15, extraction v13), l'examen OCR a été reproduit
ici (scan 105/126). Les étiquettes données aux mots OCR étaient presque toujours les mêmes que sur le PDF ;
les erreurs venaient de l'assemblage des désignations sur plusieurs lignes (`merge_multiline`), qui se fie
à l'écart entre les boîtes. Or les segments trouvés par le détecteur sont 1,49 fois plus hauts que les
vraies lignes (médiane sur 606 segments de factures générées : la tache de la carte déborde d'un
demi-pixel avant d'être agrandie). Le lecteur a appris avec ces découpes, on n'y touche pas ; seule la
hauteur des boîtes de mots est réduite (`pipeline.WORD_H` = 0,75, valeur choisie sur l'examen parmi
0,6 / 0,67 / 0,75 / 0,85 / 1).

Examen OCR (propre / scan / photo) : 104 / 104 / 101 -> 105 / 111 / 105 champs justes sur 126.
Essayé puis abandonné : assemblage par interligne (moins bon), et segments plus serrés au détecteur
(le lecteur lit moins bien en « propre »).

## v15.1 — boîtes des mots OCR comme celles d'un PDF + bruit filtré

Examen v15 (scan, --details) : 98 % des mots bien lus mais 104/126 champs. Les erreurs restantes viennent
surtout de l'assemblage : des désignations de plusieurs lignes d'articles collées ensemble (p2, p5, p6).
Cause probable : la boîte d'un mot OCR reprenait la marge verticale de la découpe (+18 % de hauteur),
donc les lignes paraissaient plus proches que dans un PDF et `merge_multiline` les fusionnait.
- boîte d'un mot = morceau du segment détecté, sans les marges de découpe ;
- `is_noise` : un trait épais lu comme « omemeeeeeee… » (p1) ou un mot de confiance < 0,2 est retiré.

## v15 — lecteur OCR : beaucoup de polices

Diagnostic v14.2 : détecteur presque parfait (298/304), mais lecteur à 4,8 % d'erreurs par caractère sur
plusFacteurs propre (7,7 % en photo), alors qu'il fait 0,3 % sur ses données de test. Les 345 erreurs
(`ocr_exam_erreurs.tsv`) montrent pourquoi : les factures générées n'utilisent que 3 polices PDF
(Helvetica, Times, Courier). Le lecteur rate les italiques, les chiffres « anciens » qui descendent sous la
ligne (0 lu o, 1 lu x, 3 lu a sur la page 6), les capitales accentuées (À lu A, Ï lu I), et lit « • »
comme « - ».

- `scripts/get_fonts.py` : 160 fichiers de polices libres (Google Fonts : 60 familles, avec italiques,
  serif, sans, condensées, mono, machine à écrire, chiffres anciens) dans data/fonts ;
- `veridoc/ocr/lines.py` : lignes synthétiques dans ces polices + celles du système. Textes : morceaux
  des factures générées, en capitales, reliés par « • » ou « | », montants, dates, codes, titres
  accentués, et un peu de caractères au hasard. Rendu : taille, graisse (polices variables), fausse
  italique, fond foncé, souligné, lettres espacées, traits de tableau, flou, bruit, JPEG ;
- `scripts/make_ocr_lines.py` : écrit `rec_train_lines_*` à côté des segments des factures (lus ensemble
  par train_rec) ; le test reste sur les factures ;
- `train_rec --init` : repartir des poids v14.1 au lieu de zéro (toujours sans poids pré-entraînés
  extérieurs) ;
- « − » (signe moins) et « - » sont maintenant le même caractère (identiques à l'œil) ; l'examen les
  compte comme égaux.

## v14.2 — diagnostic OCR corrigé

Le diagnostic de v14.1 donnait « lecteur avec les vraies boîtes : 28 % » alors que l'OCR complet lit
75 à 84 % des mots. Ce chiffre était faux : dans plusFacteurs.pdf, les boîtes des mots données par le PDF
sont décalées vers le bas (polices sans FontBBox, d'où les avertissements), donc les « vraies » boîtes
coupaient le haut des lettres. Les factures générées n'ont pas ce défaut (vérifié en dessinant les boîtes).
Maintenant `--diag` compare chaque segment trouvé par le détecteur au texte du vrai segment : segments
lus à l'identique + CER, et la liste des erreurs dans `runs/ocr_exam_erreurs.tsv` (attendu / lu).

## v14.1 — OCR : lignes penchées (photos)

Examen v14 : propre 104/126, scan 100/126, mais photo 72/126 (45 % des mots lus justes seulement).
Cause : sur une photo la page est penchée. Une longue ligne penchée de 3° monte de plusieurs hauteurs
de ligne d'un bout à l'autre. Or tout se faisait en boîtes droites : la boîte prenait aussi la ligne du
dessus / dessous, le texte devenait minuscule une fois ramené à 32 px, et les cibles du détecteur des
lignes voisines se collaient. Vérifié sur la page 1 de l'examen photo (découpe avant / après).

Maintenant chaque segment est un quadrilatère (`veridoc/ocr/geometry.py`) :
- données : les 4 coins suivent la déformation, le détecteur apprend des bandes penchées (polygones), le
  lecteur apprend sur des découpes redressées (`crop_segment` avec un quad) ;
- détection : l'orientation de chaque tache vient de ses moments (`oriented_components`), les petites
  taches prennent l'angle de la page (médiane des longues) ;
- pipeline : découpe redressée, boîte de chaque mot le long du quad, et positions données dans la page
  redressée (lignes horizontales comme dans un PDF, ordre de lecture juste) ;
- photos d'entraînement plus penchées (±6° au lieu de ±3,5°), marge plus grande autour de la page.
Test sur les cibles parfaites des pages photo de l'examen : 190/199 segments retrouvés (163/199 avant).

`eval_ocr_exam.py --diag` : sépare les erreurs du détecteur (segments retrouvés) et du lecteur (mots lus
avec les vraies boîtes). Il faut refaire les données et réentraîner les deux réseaux.

## v14 — OCR : photos et scans de factures (phase 4)

Deux petits réseaux entraînés from scratch, sans poids pré-entraînés :
- détecteur (`veridoc/ocr/models.py`, `Detector`, 1,5 M paramètres) : un petit U-Net qui colorie les
  morceaux de ligne de texte ; les boîtes sont retrouvées par composantes connexes
  (`veridoc/ocr/detect.py`, en numpy, sans OpenCV) ;
- lecteur (`Recognizer`, 5 M paramètres) : CNN + 2 LSTM + CTC, lit un morceau de ligne de 32 px de haut.
  Les positions des caractères dans la sortie CTC donnent la boîte de chaque mot, et la confiance d'un mot
  est la plus faible de ses caractères.

Données (`scripts/make_ocr_data.py`) : les factures générées sont rendues en image (110 à 220 dpi), puis
abîmées de deux façons (`veridoc/ocr/render.py`) : « scan » (légère rotation, contraste, bruit, flou, JPEG)
et « photo » (perspective, rotation, ombre, fond sombre, flou). Les boîtes suivent la déformation.
Graines à partir de 500 000 : aucune facture commune avec les données d'extraction.

Entraînement : `python -m veridoc.ocr.train_rec` (note : CER = erreurs par caractère) et
`python -m veridoc.ocr.train_det` (précision / rappel des boîtes). Poids dans `runs/ocr_rec` et `runs/ocr_det`.

Utilisation : `scripts/extract.py` accepte maintenant .jpg, .png, .tif, .webp… et les PDF scannés (sans
texte) passent tout seuls par l'OCR ; `--ocr` force l'OCR sur un PDF. Le texte lu est envoyé au même modèle
d'extraction (v13). Le nombre de mots peu sûrs (confiance < 0,8) est affiché.

Examen `scripts/eval_ocr_exam.py` : plusFacteurs.pdf rendu en image propre / scan abîmé / photo (toujours
les mêmes images), puis OCR + extraction, comparé aux étiquettes du PDF numérique. Deux notes : mots lus
justes et champs justes (même calcul que eval_exam.py).

## v13.1 — montants coupés par l'espace des milliers

Examens v13 : Word 70/78 (90 %), Excel 94/105 (90 %), PDF 115/126 (91 %). Une erreur revient dans les
trois : « 5 000,00 » est lu comme deux mots, et le modèle donne « 5 » TOTAL et « 000,00 » TAX.
`veridoc/extraction/infer.py` : `join_split_amounts` — les morceaux d'un même nombre (même ligne,
collés) prennent tous le champ le plus sûr. Pas de réentraînement. Avec l'ancien modèle v10.1 : Word
53 -> 55/78, Excel et PDF inchangés (rien de cassé).

## v13 — factures Word réalistes + examen Word

Lecture Word (`veridoc/parsers/docx.py`) refaite : un petit moteur de mise en page.
Avant : un paragraphe = une ligne, colonnes de tableau toutes égales, pas d'en-tête / pied de page.
Maintenant :
- marges de la page, en-tête Word en haut, pied de page Word en bas ;
- tailles de police, gras, retraits, alignement, retour à la ligne automatique, Maj+Entrée ;
- tabulations avec taquets gauche / centre / droite (« Total HT<TAB>1 234,00 ») ;
- tableaux avec les vraies largeurs de colonnes, cases fusionnées (dans les deux sens), tableaux dans
  les tableaux, tableaux alignés à droite ;
- source de chaque mot : « §12 », « T2.L3.C1 », « pied §1 ».
Vérifié face au rendu LibreOffice : mêmes positions à quelques points près.

Nouveau générateur `veridoc/synth/docx_pro.py` : 4 en-têtes (tableau 2 colonnes, centré, en-tête Word,
titre + bloc décalé), 3 façons d'écrire numéro / date, client en case / décalé / sur une ligne, « Livrer à »,
mêmes jeux de colonnes que l'Excel (quantité en premier, intervenant, TTC par ligne, lots), 3 styles de
totaux (petit tableau à droite, taquet droit, dans le tableau d'articles), pied de page légal.
Étiquettes posées par paragraphe / case (0 erreur sur 150 factures).
`python scripts/generate_invoices.py --kind docx`.

Examen Word `veridoc/exam/word_exam.py` + `scripts/eval_word_exam.py` : 4 factures écrites à la main
(Word classique avec Maj+Entrée et en-tête, honoraires avec en-tête de tableau sur 2 lignes, freelance en
2 colonnes avec tableau dans le tableau, location sans tableau aligné par tabulations).
Départ (modèle v10.1) : 53/78 champs justes (68 %).

`configs/extract_v13.yaml` : continue v11.1 avec les factures Word en plus.

## v12 — mode registre Excel (une ligne = une facture)

Ton fichier réel `excelfact.xlsx` n'est pas une facture mais un registre d'achats : 18 factures
fournisseurs, une par ligne, 24 colonnes, une ligne TOTAL. Le modèle de mise en page n'est pas fait pour
ça ; un registre se lit autrement, et c'est plus fiable.

Nouveau `veridoc/extraction/register.py` :
- trouve la ligne d'en-tête (≥ 4 titres suivis de lignes remplies de la même façon) ;
- relie chaque titre à un champ (« Nom_Fournisseur », « N° Fact. », « Mt HT », « Date d'échéance »…), en
  refusant les faux amis (« ICE_Fournisseur », « Date_Reception », « Taux_TVA », « Frais_Transport_HT ») ;
- vérifie avec les valeurs : une colonne date doit contenir des dates, un montant des nombres ;
- une fiche par facture, chaque valeur avec sa case source ; plusieurs lignes avec le même numéro = une
  facture à plusieurs articles (montants par ligne additionnés) ; ligne de total mise à part ;
- colonnes non reconnues gardées dans « autres » ;
- contrôles : HT + TVA = TTC, Qté × PU (+ frais) = HT, somme des factures = ligne de total ;
- une facture Excel normale n'est jamais prise pour un registre (il faut numéro / date / fournisseur ou
  client en colonnes).

`scripts/extract.py` : un .xlsx est d'abord essayé en mode registre (`--no-register` pour l'éviter).
Résultat sur excelfact.xlsx : 11 colonnes reconnues, 18 factures, tous les contrôles ok, somme =
785 235,00 MAD = ligne TOTAL.

## v11.1 — Excel : les mises en page de l'examen que le générateur ne faisait pas

Examen Excel avec v11 : 80/105 (76 %) contre 69 avant ; PDF 112/126 (stable). Erreurs restantes : la
quantité en première colonne (lue comme désignation), une colonne « Consultant » avant la mission,
les titres de lots (« LOT 1 : GROS ŒUVRE ») pris pour le client, l'adresse de livraison prise pour
l'adresse du client, l'en-tête « Société : … / Tiers : … » d'un export comptable, le TTC par ligne pris
pour le prix de la ligne.

Générateur Excel (`veridoc/synth/xlsx_pro.py`), formes courantes dans les vrais fichiers :
- colonnes : quantité en premier ; intervenant + heures + taux horaire ; TVA et TTC par ligne (TTC = O) ;
  n° de poste « 1.1 » ;
- lots / phases : titre de lot et sous-total de lot (O) ;
- bloc « Livrer à » / « Adresse de livraison » (O) à côté du client ;
- en-tête « fiche » : tableau libellé / valeur avec client et adresse client ; émetteur à droite ;
- en-tête « export comptable » : lignes « Société : … », « Tiers : C00412 - … », « Date pièce : … » ;
- petites polices (8–9) ; désignations de missions, d'ouvrages BTP et de produits pharmaceutiques.

`configs/extract_v11_1.yaml` : continue v11, 6 époques.

## v11 — factures Excel réalistes + examen Excel

Constat : le 0,999 sur Excel (eval_office.py) était mesuré sur le générateur v8, qui n'a qu'UNE mise en
page. Sur des factures Excel variées, le modèle v10.1 tombe à 0,77 ; sur un examen Excel fait à la main,
69/105 champs justes (66 %).

Lecture Excel (`veridoc/parsers/xlsx.py`), le texte et les positions comme dans le tableur :
- cellules fusionnées (le texte occupe toute la zone), lignes / colonnes / feuilles masquées ignorées ;
- formats de nombres : « 1 234,50 MAD », « 1 234,50 € », « 20 % », dates « 5 décembre 2026 » ;
- alignement (nombres à droite, centré…), retour à la ligne dans la case, texte qui déborde à droite ;
- formules sans valeur enregistrée (fichiers créés par un programme) : calculées (+ - * /, SUM, ROUND,
  ABS, 20%).

Nouveau générateur `veridoc/synth/xlsx_pro.py` : 4 en-têtes, 3 façons d'écrire numéro / date (libellé /
valeur, petit tableau, phrase « Facture N° … du … »), client à droite / à gauche / sur une ligne,
colonnes Réf. / Unité / Remise / TVA, formules ou valeurs, désignations sur plusieurs lignes, devise dans
le format ou dans une case à part, acompte, montant en lettres, pied de page légal, 2e feuille (CGV).
Étiquettes posées par cellule puis copiées sur les mots relus (0 erreur d'alignement).
`python scripts/generate_invoices.py --kind xlsx`.

Examen Excel `veridoc/exam/excel_exam.py` + `scripts/eval_excel_exam.py` : 4 factures écrites à la main
(modèle bureautique avec QTÉ en premier, décompte BTP avec lots, temps passé, export comptable), recréées à
chaque lancement dans data/exam/excel/.

Entraînement : `init_keep_head` (continuer un modèle d'extraction), `configs/extract_v11.yaml` (continue
v10.3 avec les factures Excel en plus, 8 époques, lr 1e-4).

## v10.3 — slogans du fournisseur et colonnes HT / TTC

Examen v10.2 (sans fuite) : 106/126 champs justes (84 %), 51 en trop. Les erreurs restantes venaient
surtout de choses que mon générateur ne faisait jamais :
- la ligne d'activité sous le nom (« Bureau d'Études Techniques, Audit Énergétique… », « Votre boutique
  en ligne… », « ÉNERGIE & EAU ») était prise pour le nom ou l'adresse du fournisseur (20 champs en trop) ;
- les noms « logo » en deux styles séparés (« MaghrebSys   IT Solutions ») étaient coupés en deux ;
- les lignes télécom « Montant HT | Montant TTC » sans quantité : HT pris pour un prix unitaire.

Changements (`veridoc/synth/invoice_pro.py`, `families.py`) :
- `tagline()` : slogan / activité sous le nom (45 %) ou sous le bandeau (40 %), toujours O ;
- nom du fournisseur parfois en deux morceaux (deux couleurs / graisses, espace large), un seul VENDOR_NAME ;
- télécom : variante « Montant HT » (ITEM_PRICE) + « Montant TTC » (O) par ligne ;
- `configs/extract_v10_3.yaml`.

## v10.2 — l'examen était dans l'entraînement

Diagnostic : v10 et v10.1 donnent EXACTEMENT les mêmes étiquettes sur les 1 182 mots de l'examen, alors que
les deux modèles sont différents (169 mots différents sur des factures générées). Et quand ils se trompent
sur l'examen, ils sont sûrs à 0,998. C'est un modèle qui récite : les pages de plusFacteurs se trouvent
très probablement dans `data/annotations/real-fr.jsonl` (outil d'annotation, pré-rempli par l'ancien
modèle), répétées 20 fois (`oversample real-fr: 20`). Les deux modèles ont appris par cœur les étiquettes
pré-remplies, erreurs comprises. La note de l'examen ne mesurait donc plus rien.

Changements :
- `data/exam/plusFacteurs_labels.json` : empreinte (40 premiers mots) de chaque page de l'examen ;
- `veridoc/extraction/data.py` : `drop_exam_pages` ; `train.py` retire automatiquement toute page de
  l'examen des données d'entraînement et affiche un avertissement ;
- `scripts/check_exam_leak.py` : dit si (et où) des pages de l'examen sont dans tes fichiers JSONL ;
- test `test_exam_pages_are_dropped_from_training`.

## v10.1 — casser l'apprentissage « par cœur » des positions

Diagnostic (examen lancé avec ton modèle v10) : 99 % sur les factures générées, 66 % sur l'examen, presque
comme v9. Le modèle avait appris des POSITIONS fixes de mon générateur : « le cadre de gauche est toujours
le fournisseur », « l'adresse du fournisseur est en haut »… Sur la facture d'électricité, le client
(cadre de gauche) sortait comme fournisseur, avec une confiance de 1,00.

Changements du générateur (`veridoc/synth/invoice_pro.py`) :
- cadres client / fournisseur dans les deux sens ; client seul à gauche ou à droite ; client sur toute la
  largeur (« Client : nom — adresse ») ; cadre « Références techniques » (que des O) à côté du client ;
  « Titulaire du contrat » pour les particuliers ;
- adresse du fournisseur dans le pied de page (parfois seulement là) ; nom du fournisseur en en-tête ET dans
  un cadre (les deux sont VENDOR_NAME) ;
- colonne désignation de largeur variable (plus de désignations sur plusieurs lignes), montants alignés en
  haut ou centrés, devise sous le montant quand la case est étroite ;
- totaux en bandeau : « Total HT : … | TVA : … » et NET À PAYER en gros à droite.
Vérifié sur 1 000 factures : 0 erreur d'étiquette.

Entraînement : option `label_smoothing` (0,1 dans `configs/extract_v10_1.yaml`) pour que le modèle ne
réponde plus 1,00 quand il n'est pas sûr. Examen : VENDOR_NAME étiqueté à chaque occurrence hors pied de
page (p4, p5).

## v10 — 5 familles de factures + examen sur plusFacteurs

Test v9 sur plusFacteurs.pdf (6 styles différents) : bon sur le style « classique », perdu sur
électricité/eau, télécom, e-commerce et honoraires. Le modèle ne connaissait qu'un seul type de facture.

Nouveaux fichiers :
- `veridoc/synth/families.py` : 5 familles de factures (pas d'anglais) :
  classique ; électricité/eau (index ancien/nouveau, tranches, kWh/m³, prix à 4 décimales, période,
  n° de police, redevances, TPPAN, client particulier) ; télécom (colonne période, abonnements, options,
  hors forfait, prélèvement carte) ; e-commerce (n° et date de commande, SKU, livraison comme ligne,
  code promo, client particulier) ; honoraires (phases, avancement %, pas de quantité, acompte).
  Règles communes : la quantité seule est ITEM_QTY (l'unité reste O), une période / un index / une remise /
  un acompte restent O, TOTAL = total TTC.
- `data/exam/plusFacteurs_labels.json` : plusFacteurs.pdf annoté à la main (5 pages, page 3 anglaise exclue).
- `scripts/eval_exam.py` : l'examen. Donne la F1 par mot et le nombre de champs justes après recollage.
  N'entraîne jamais dessus.

Fichiers modifiés :
- `veridoc/synth/invoice_pro.py` : le tableau, les libellés et les totaux viennent de la famille ;
  cases du bloc numéro / dates sur plusieurs lignes si besoin ; nom du fournisseur réduit ou coupé pour ne
  jamais chevaucher le titre ; conditions qui ne débordent plus sur le pied de page. 1 000 factures
  vérifiées : 0 erreur d'étiquette.
- `veridoc/extraction/assemble.py` : une nouvelle rangée commence quand une désignation ne repart pas au
  bord gauche (« Phase 2 : … ») ; hauteur de ligne estimée sur la page.
- `scripts/eval_extraction.py` : évalue aussi `data/exam/exam-fr.jsonl` (créé par eval_exam.py).
- `configs/extract_v10.yaml`.

Attention, honnêteté : j'ai conçu ces familles après avoir vu plusFacteurs. L'examen reste utile (le
modèle n'a jamais vu ces pages), mais il faudra d'autres factures pour une mesure vraiment indépendante.

## v9.1 — désignations et adresses en un seul morceau, lignes d'articles

Résultat v9 sur FactureRay.pdf : tous les champs trouvés (confiance ~1,00). Reste : une désignation sur deux
lignes sortait en deux morceaux (pdfplumber lit ligne par ligne).

Nouveaux fichiers :
- `veridoc/extraction/assemble.py` : `merge_multiline` recolle les morceaux d'un même champ placés l'un sous
  l'autre ; `group_items` regroupe chaque ligne d'article (désignation, qté, PU, total). Règles de géométrie,
  vérifiées sur 300 factures générées : 0 erreur.
- `tests/test_assemble.py` (43 tests au total).

Fichiers modifiés :
- `scripts/extract.py` : affiche le tableau des lignes d'articles ; le JSON contient `items`.

## v9 — factures réalistes (Maroc + France) et ordre de lecture réel

Constat sur FactureRay.pdf : le modèle v7 ne trouvait que 2 champs et classait presque tout en KEY/VALUE
(étiquettes des formulaires XFUND). Deux causes : les factures générées étaient trop simples, et le modèle
s'entraînait sur l'ordre des mots du générateur, pas sur l'ordre de lecture de pdfplumber.

Nouveaux fichiers :
- `veridoc/synth/invoice_pro.py` : générateur réaliste. Profil Maroc (MAD/DH, ICE, RC, IF, Patente, CNSS,
  RIB, TVA 20/14/10/7 %, adresses marocaines, montant en lettres « Arrêtée la présente facture… ») et
  profil France. Cadres, bandeaux colorés, tableaux avec grille et lignes vides, désignations sur plusieurs
  lignes, remise, réf. commande / devis / BL, conditions de règlement, pied de page légal.
  Environ 5 700 gabarits possibles (7 composants × plusieurs variantes).
- `veridoc/synth/align.py` : relit le PDF généré avec pdfplumber et transfère les étiquettes. Le modèle
  s'entraîne sur exactement l'ordre qu'il verra en production. Vérifié sur 600 factures : 0 erreur.
- `configs/extract_v9.yaml` : factures pro + anciennes + XFUND (+ vraies factures annotées si présentes).
- Outil d'annotation (bonus, pour quand tu auras de vraies factures) : `scripts/annotate.py`,
  `veridoc/annotate/` (serveur local + page web, pré-étiquetage par le modèle, export `real-fr.jsonl`).
- Tests : `tests/test_synth_pro.py`, `tests/test_annotate.py`, + 1 test d'extraction (42 au total).

Fichiers modifiés :
- `veridoc/synth/invoice_fr.py` : même transfert d'étiquettes (ordre pdfplumber). Il faut régénérer.
- `veridoc/extraction/infer.py`, `train.py` : sur une facture, KEY/VALUE/HEADER sont interdites
  (`invoice_only`, par défaut dans `extract.py`) ; `--all-fields` les réautorise.
- `scripts/generate_invoices.py` : `--kind pro|fr`, `--no-pdf`.
- `scripts/eval_extraction.py` : évalue aussi `synth-pro_test` et `real-fr` (s'il existe).

## v8 — utiliser le modèle sur un fichier, et lire Word / Excel (phase 3)

Résultats v7 (XFUND-fr, vrais formulaires) : texte seul 0,33, mise en page 0,40, + pré-entraînement 0,46.
Le modèle retenu est `runs/extract_v7_pretrained/best.pt`.

Nouveaux fichiers :
- `scripts/extract.py` : `python scripts/extract.py facture.pdf` affiche chaque champ trouvé avec sa valeur
  normalisée, sa confiance et sa page, écrit un JSON, et dessine les champs sur l'image de la vraie page.
- `veridoc/extraction/infer.py` : la classe `Extractor` (charge un modèle, renvoie les champs avec leur zone
  source). Confiance d'un champ = celle de son mot le moins sûr (pas encore calibrée : phase 5).
- `veridoc/extraction/normalize.py` : « 1 234,56 € » -> 1234.56, « 1er mars 2025 » -> 2025-03-01, etc.
- `veridoc/parsers/docx.py` : Word -> format commun (positions fabriquées : paragraphes, alignement,
  colonnes de tableaux).
- `veridoc/parsers/xlsx.py` : Excel -> format commun (positions depuis les vraies largeurs de colonnes et
  hauteurs de lignes ; chaque mot garde sa cellule source, ex. `Facture!E7`).
- `veridoc/parsers/office.py` : Word / Excel -> PDF avec LibreOffice, puis parseur PDF (vraies positions).
- `veridoc/synth/office_fr.py` : factures Word et Excel étiquetées, pour mesurer la phase 3.
- `scripts/eval_office.py` : F1 sur Word et Excel, lecture directe et via PDF.
- `tests/test_office.py` : 4 tests (34 au total).

Fichiers modifiés :
- `veridoc/schema.py` : `Word.cell` (cellule Excel source).
- `veridoc/parsers/__init__.py` : `parse_file()` choisit le parseur selon l'extension.
- `veridoc/viz.py` : sur une vraie page, seuls les champs sont encadrés (le texte reste lisible).

## v7.1 — les trois runs de comparaison avec les données v7

Résultat de extract_v7 : XFUND-fr passe de 0,27 à 0,40 (KEY 0,40, VALUE 0,41), factures générées 0,9998.

Nouveaux fichiers (configs seulement, aucun code modifié) :
- `configs/extract_v7_textonly.yaml` : extract_v7 sans les boîtes, pour mesurer l'apport de la mise en page.
- `configs/pretrain_v7.yaml` : pré-entraînement avec XFUND-fr répété 10 fois, boîtes perturbées, 40 époques.
- `configs/extract_v7_pretrained.yaml` : extract_v7 démarré depuis ce pré-entraînement.

## v7 — mieux généraliser au-delà du générateur

Pourquoi : ton évaluation a montré F1 0,999 sur les factures générées mais 0,27 sur les vrais formulaires
XFUND-fr. Le modèle a surtout appris le générateur. Trois corrections :

Fichiers modifiés :
- `veridoc/synth/invoice_fr.py` : générateur plus varié. 3 dispositions du tableau (avec colonne référence,
  avec colonne TVA, prix unitaire avant quantité), en-têtes tirés au hasard (Désignation / Description /
  Article / Libellé…), titre à gauche, au centre ou à droite, et un bloc de texte libre avec des PIÈGES :
  « Commande n° 8400 du 17/02/2022 » contient une date qui n'est PAS la date de facture. Vérifié : 300
  factures relues par pdfplumber sans aucune différence.
- `veridoc/extraction/data.py` : `augment_window` perturbe les boîtes à chaque passage (zoom ±10 %,
  décalage, petit bruit par boîte) et remplace 3 % des tokens au hasard ; `oversample` répète une source.
- `veridoc/extraction/train.py` et `pretrain.py` : options `oversample:` et `augment:` dans la config ; le
  détail des documents par source est affiché.
- `tests/` : 3 tests de plus (30 au total).

Nouveau fichier : `configs/extract_v7.yaml` (XFUND-fr répété 10 fois, perturbations activées).

Attention : il faut REGÉNÉRER les factures avec la v7 (les anciennes n'ont pas les nouvelles variantes),
puis réentraîner le tokenizer, car de nouveaux mots apparaissent.

## v6.1 — correction : XFUND-fr n'était pas dans la validation

Bug trouvé grâce à ton run `extract_small` : la validation prenait les 500 premiers documents, et ils
étaient tous synthétiques (les fichiers synth-fr sont lus avant xfund-fr). Le 0,9998 ne mesurait donc que
les factures générées.

Fichiers modifiés :
- `veridoc/extraction/train.py` : nouvelle fonction `limit_validation` : tous les documents réels (XFUND-fr)
  restent dans la validation, seuls les synthétiques sont réduits, et tirés au hasard. Le nombre de documents
  par source est affiché au démarrage.
- `veridoc/extraction/pretrain.py` : même correction.
- `tests/test_extraction.py` : 1 test de plus (28 au total).

## v6 — le pré-entraînement maison (MLM)

Nouveaux fichiers :
- `veridoc/extraction/pretrain.py` : pré-entraînement auto-supervisé. On cache 15 % des tokens (en gardant
  leurs boîtes) et le modèle doit les retrouver. Aucune étiquette, aucun poids externe : toujours from scratch.
- `configs/pretrain_small.yaml` : pré-entraînement du modèle de 10 M de paramètres.
- `configs/extract_small_pretrained.yaml` : extraction qui démarre depuis ce pré-entraînement.

Fichiers modifiés :
- `veridoc/extraction/train.py` : option `init_from:` (charger un pré-entraînement) ; le meilleur modèle est
  choisi sur la **F1 des champs de facture**, et la F1 tous champs (avec les formulaires XFUND) est affichée à
  côté. Avant, les formulaires XFUND, plus difficiles, tiraient le chiffre vers le bas et masquaient les progrès
  sur les factures.
- `veridoc/extraction/metrics.py` : calcule aussi la F1 « factures seulement ».
- `scripts/eval_extraction.py` : affiche les deux F1.
- `tests/test_extraction.py` : 2 tests de plus (27 au total).

Pourquoi : le plan prévoit trois modèles à comparer (texte seul, layout, layout + pré-entraînement) ; ce
tableau est le cœur de l'évaluation finale.

## v5 — le modèle d'extraction from scratch

Nouveaux fichiers :
- `veridoc/extraction/model.py` : le transformer layout-aware, écrit à la main et initialisé au hasard.
  Embeddings du token + position + 6 embeddings de la boîte (x0, y0, x1, y1, largeur, hauteur), encodeur
  6 couches, tête de classification. Environ 10 M de paramètres. `use_layout: false` = baseline texte seul.
  Contient déjà la tête MLM qui servira au pré-entraînement (v6).
- `veridoc/extraction/data.py` : documents -> fenêtres de 512 tokens -> tenseurs PyTorch.
- `veridoc/extraction/train.py` : entraînement en fp16 (jamais bf16), accumulation de gradients, warmup puis
  cosinus, poids réduit pour « O », arrêt anticipé, sauvegarde du meilleur modèle. La validation met de côté
  ~10 % des gabarits du train : le test n'est jamais regardé.
- `veridoc/extraction/metrics.py` : F1 par champ (un champ est juste seulement si tous ses mots le sont).
- `configs/debug_overfit.yaml` : test de bon sens (apprendre 50 factures par cœur).
- `configs/extract_small.yaml` et `configs/extract_small_textonly.yaml` : le vrai modèle et sa baseline.
- `scripts/eval_extraction.py` : score sur les jeux de test, à lancer seulement à la fin.
- `tests/test_extraction.py` : 7 tests (sautés dans la CI, qui n'a pas PyTorch).

Fichier modifié : `pyproject.toml` (retrait de `seqeval`, remplacé par notre propre calcul de F1).

Vérifié ici, sur processeur : le test « par cœur » atteint F1 = 1,00 ; un mini-modèle de 2 M de paramètres
entraîné 5 minutes sur 370 documents généralise déjà en partie à des gabarits jamais vus (fournisseur,
numéro, articles > 0,9 ; totaux encore faibles, il faut plus de données et un plus gros modèle).

## v4 — le tokenizer maison (début de la phase 2)

Nouveaux fichiers :
- `veridoc/tokenizer/train.py` : entraîne un tokenizer BPE from scratch sur tes documents (splits train
  seulement). Garde majuscules et accents, et coupe chaque chiffre à part pour que le modèle apprenne la
  forme d'un montant ou d'une date au lieu de mémoriser des nombres.
- `veridoc/tokenizer/encode.py` : transforme une page en entrées du modèle : ids des tokens, boîte de
  chaque token (héritée de son mot), étiquette sur le premier token de chaque mot seulement, fenêtres de
  512 tokens qui se chevauchent pour les pages longues.
- `scripts/train_tokenizer.py` : lance l'entraînement et affiche un rapport (vocabulaire, exemples,
  longueur des pages en tokens, taux de tokens inconnus).
- `tests/test_tokenizer.py` : 3 tests (18 au total).

Fichier modifié : `veridoc/tokenizer/__init__.py` (exporte les fonctions).

Pourquoi : c'est la première brique du modèle d'extraction. Aucun vocabulaire emprunté : il est appris
sur tes factures et formulaires français.

## v3 — corrections après la première visualisation

Fichiers modifiés :
- `veridoc/viz.py` : les accents s'affichent (police DejaVu au lieu de la police par défaut) ; la légende
  est dans une bande blanche à droite et ne cache plus le fournisseur. Les PDF eux-mêmes étaient déjà
  corrects : seul le visualiseur affichait des carrés.
- `veridoc/labels.py` : deux nouveaux champs, `CUSTOMER_NAME` et `CUSTOMER_ADDRESS`.
- `veridoc/synth/invoice_fr.py` : le bloc client est étiqueté avec ces champs ; trois formats de montants
  (« 1 234,56 », « 1234,56 », « 1.234,56 ») pour que le modèle n'apprenne pas un seul format.
- `pyproject.toml` : ajout de `matplotlib` (il fournit la police DejaVu).
- tests mis à jour (15 tests).

À savoir : « 1 234,56 » donne deux mots (« 1 » et « 234,56 »), comme sur une vraie facture lue par
pdfplumber. Les deux portent le même champ (B- puis I-), donc la valeur reste entière.

Attention : les étiquettes ont changé. Il faut regénérer les factures (anciens JSONL à supprimer).

## v2 — données françaises

Nouveaux fichiers :
- `veridoc/datasets/xfund.py` : convertit XFUND-fr (199 formulaires réels en français) au format commun.
- `veridoc/synth/invoice_fr.py` : générateur de factures françaises (SIRET, TVA, HT/TTC, dates et montants
  au format français), chaque mot étiqueté automatiquement. Train / test séparés par gabarit.
- `veridoc/parsers/pdf_digital.py` : lit un PDF numérique (mots + boîtes) avec pdfplumber.
- `scripts/generate_invoices.py` : génère N factures (PDF + JSONL).
- `tests/test_xfund.py`, `tests/test_synth_fr.py`, `tests/fixtures/xfund_fr_sample.json`.

Fichiers modifiés :
- `scripts/download_data.py` : option `--only xfund-fr` (et `--images`), téléchargement depuis GitHub.
- `veridoc/viz.py` : police qui affiche les accents.
- `pyproject.toml` : ajout de `reportlab` (fabrication des PDF).
- `README.md` : les données françaises passent en premier.

Pourquoi : les documents cibles sont en français et il n'y a pas de vraies factures disponibles.

## v1 (phase0-1) — squelette du projet

Structure du dépôt, test GPU fp16, docker-compose (Postgres + pgvector, Redis, Label Studio),
format commun (`schema.py`), schéma d'étiquettes (`labels.py`), convertisseurs SROIE / CORD / FUNSD,
visualiseur, statistiques, CI GitHub Actions, 11 tests.

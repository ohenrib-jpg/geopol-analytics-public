"""
Événements de l'étude multi-blocs, recopiés du protocole fixé le 11/11/2026 (addendum 103,
`Flask/modules/archive/protocols/multibloc_political_crises.md`, listes, décisions et confirmations comprises).

Une ligne par événement : (pays, groupe, type, jour du choc, moment, intitulé, confusion, parties).
- pays : ISO 3166-1 du pays du choc (crise intérieure, défiance) ; pour une crise interétatique, None et `parties`.
- groupe : 'crise', 'defiance', 'interetatique'.
- jour : jour du choc dans le fuseau du pays ; moment : None (heure inconnue : la base est la dernière clôture avant ce
  jour, P4), 'HH:MM' (heure locale publique), ou 'apres_cloture' (après la clôture du marché du pays ce jour-là).
- confusion : True pour un événement marqué CONFUSION (mesuré, hors de l'estimation, P2).
Les effets « boule de neige » ne sont jamais des événements. Ne rien modifier ici sans modifier le protocole.
"""

from typing import NamedTuple, Optional, Tuple

AC = 'apres_cloture'


class Event(NamedTuple):
    country: Optional[str]
    group: str
    kind: str
    day: str
    moment: Optional[str]
    label: str
    confusion: bool = False
    parties: Tuple[str, ...] = ()


def C(cc, kind, day, moment, label, confusion=False):
    return Event(cc, 'crise', kind, day, moment, label, confusion)


def D(cc, carrier, day, moment, label):
    return Event(cc, 'defiance', carrier, day, moment, label)


def IS(parties, day, moment, label, confusion=False):
    return Event(None, 'interetatique', 'interetatique', day, moment, label, confusion, tuple(parties))


EVENTS: Tuple[Event, ...] = (
    # France
    C('FR', 'dissolution', '1997-04-21', '20:00', 'Dissolution par Jacques Chirac'),
    C('FR', 'dette', '2012-01-13', AC, "S&P retire le AAA (AA+)"),
    C('FR', 'dette', '2012-11-19', AC, "Moody's retire le Aaa (Aa1)"),
    C('FR', 'dette', '2013-07-12', AC, 'Fitch retire le AAA (AA+)'),
    C('FR', 'chute', '2014-08-25', None, 'Démission du gouvernement Valls I'),
    C('FR', 'dette', '2024-05-31', AC, 'S&P : AA-'),
    C('FR', 'dissolution', '2024-06-09', AC, 'Dissolution après les européennes'),
    C('FR', 'chute', '2024-12-02', None, '49.3 de Barnier (censure du 04/12)'),
    C('FR', 'chute', '2025-08-25', None, 'Bayrou annonce le vote de confiance'),
    C('FR', 'dette', '2025-09-12', AC, 'Fitch : A+'),
    C('FR', 'chute', '2025-10-06', None, 'Démission de Lecornu'),
    C('FR', 'dette', '2025-10-17', AC, 'S&P : A+'),
    D('FR', 'peuple', '2002-04-21', None, 'Le Pen au second tour'),
    D('FR', 'peuple', '2005-05-29', None, '« Non » au référendum européen'),
    D('FR', 'peuple', '2014-05-25', None, 'FN en tête des européennes'),
    D('FR', 'peuple', '2017-04-23', None, 'Le Pen au second tour'),
    D('FR', 'peuple', '2018-11-17', None, 'Premier acte des Gilets jaunes'),
    D('FR', 'peuple', '2019-05-26', None, 'RN en tête des européennes'),
    D('FR', 'peuple', '2022-04-10', None, 'Le Pen au second tour'),
    D('FR', 'peuple', '2022-06-19', None, 'Perte de la majorité absolue'),
    D('FR', 'peuple', '2023-01-19', None, 'Première grève nationale contre la réforme des retraites'),
    D('FR', 'representants', '2026-01-23', None, '49.3 du budget 2026, deux motions de censure'),
    D('FR', 'peuple', '2026-10-01', None, 'Mouvement lycéen'),
    # Allemagne
    C('DE', 'dissolution', '2005-05-22', AC, 'Schröder annonce des élections anticipées'),
    C('DE', 'chute', '2017-11-19', None, 'Échec de la coalition « Jamaïque »'),
    C('DE', 'crise de coalition', '2018-07-01', None, 'Seehofer offre sa démission'),
    C('DE', 'crise politique', '2020-02-05', None, "Thuringe : Kemmerich élu avec les voix de l'AfD"),
    C('DE', 'budget', '2023-11-15', None, 'Cour constitutionnelle : 60 milliards du fonds climat'),
    C('DE', 'chute', '2024-11-06', AC, 'Fin de la coalition « feu tricolore »', confusion=True),
    D('DE', 'peuple', '2017-09-24', None, "L'AfD entre au Bundestag"),
    D('DE', 'peuple', '2024-01-08', None, 'Semaine d\'action des agriculteurs'),
    D('DE', 'peuple', '2024-09-01', None, 'AfD en tête en Thuringe'),
    D('DE', 'peuple', '2025-02-23', None, 'AfD deuxième aux fédérales'),
    D('DE', 'representants', '2025-05-06', None, "Merz échoue au premier tour d'investiture"),
    D('DE', 'peuple', '2026-09-06', None, 'AfD en tête en Saxe-Anhalt'),
    # Royaume-Uni
    C('GB', 'dette', '2013-02-22', AC, "Moody's retire le AAA"),
    C('GB', 'dissolution', '2017-04-18', None, 'May annonce des élections anticipées'),
    C('GB', 'chute', '2019-05-24', None, 'May annonce sa démission'),
    C('GB', 'crise constitutionnelle', '2019-08-28', None, 'Suspension du Parlement'),
    C('GB', 'dissolution', '2019-10-29', AC, 'Les Communes votent des élections anticipées'),
    C('GB', 'chute', '2022-07-05', AC, 'Démissions de Sunak et Javid'),
    C('GB', 'dette', '2022-09-23', None, '« Mini-budget » Truss-Kwarteng'),
    C('GB', 'dissolution', '2024-05-22', AC, 'Sunak annonce des élections anticipées'),
    C('GB', 'chute', '2026-06-19', None, 'Makerfield : victoire de Burnham (résultat du 19/06), chute de Starmer'),
    D('GB', 'peuple', '2014-05-25', None, 'UKIP en tête des européennes'),
    D('GB', 'peuple', '2016-06-24', None, 'Brexit (résultat du 24/06)'),
    D('GB', 'peuple', '2017-06-09', None, 'Parlement sans majorité (résultat du 09/06)'),
    D('GB', 'peuple', '2019-05-26', None, 'Brexit Party en tête des européennes'),
    D('GB', 'peuple', '2025-05-02', None, 'Percée de Reform UK aux locales (résultats du 02/05)'),
    D('GB', 'peuple', '2026-05-08', None, 'Élections écossaises, galloises et locales (résultats du 08/05)'),
    # Japon
    C('JP', 'censure', '1993-06-18', None, 'Défiance votée contre Miyazawa, dissolution'),
    C('JP', 'chute', '1994-04-08', None, 'Démission de Hosokawa'),
    C('JP', 'dette', '2002-05-31', None, "Moody's : A2"),
    C('JP', 'chute', '2007-09-12', None, "Démission d'Abe"),
    C('JP', 'chute', '2008-09-01', AC, 'Démission de Fukuda', confusion=True),
    C('JP', 'chute', '2010-06-02', None, 'Démission de Hatoyama'),
    C('JP', 'dette', '2011-01-27', None, 'S&P : AA-'),
    C('JP', 'dette', '2011-08-24', None, "Moody's : Aa3"),
    C('JP', 'dissolution', '2012-11-14', None, 'Noda annonce la dissolution'),
    C('JP', 'dette', '2014-12-01', None, "Moody's : A1"),
    C('JP', 'dette', '2015-09-16', None, 'S&P : A+'),
    C('JP', 'chute', '2021-09-03', None, 'Suga renonce à se représenter'),
    C('JP', 'chute', '2024-08-14', None, 'Kishida renonce à se représenter'),
    C('JP', 'chute', '2025-09-07', None, "Démission d'Ishiba"),
    C('JP', 'crise de coalition', '2025-10-10', None, 'Le Komeito quitte la coalition'),
    C('JP', 'dissolution', '2026-01-19', AC, 'Takaichi annonce la dissolution'),
    D('JP', 'peuple', '2009-08-30', None, 'Victoire écrasante du Parti démocrate'),
    D('JP', 'peuple', '2012-12-16', None, 'Désaveu du Parti démocrate'),
    D('JP', 'peuple', '2024-10-27', None, 'La coalition perd la majorité à la Chambre basse'),
    D('JP', 'peuple', '2025-07-20', None, 'La coalition perd la majorité à la Chambre haute'),
    # Corée du Sud
    C('KR', 'dette', '1997-11-21', '22:20', "Demande d'aide au FMI"),
    C('KR', 'destitution', '2004-03-12', None, 'Destitution votée contre Roh Moo-hyun'),
    C('KR', 'destitution', '2016-12-09', None, 'Destitution votée contre Park Geun-hye'),
    C('KR', 'destitution', '2017-03-10', None, 'La Cour constitutionnelle révoque Park'),
    C('KR', 'coup', '2024-12-03', '22:27', 'Loi martiale de Yoon Suk-yeol'),
    C('KR', 'destitution', '2025-04-04', None, 'La Cour constitutionnelle révoque Yoon'),
    D('KR', 'peuple', '2008-05-02', None, "Manifestations contre l'importation de bœuf américain"),
    D('KR', 'peuple', '2016-10-24', AC, 'Révélation de l\'affaire Choi Soon-sil (JTBC)'),
    D('KR', 'peuple', '2024-04-10', None, 'Législatives : défaite du parti présidentiel'),
    # Inde
    C('IN', 'chute', '1997-11-28', None, 'Le Congrès retire son soutien à Gujral'),
    C('IN', 'chute', '1999-04-14', None, "L'AIADMK retire son soutien à Vajpayee"),
    C('IN', 'dissolution', '2004-01-27', AC, 'Recommandation de dissolution (« India Shining »)'),
    C('IN', 'crise de coalition', '2008-07-08', None, "La gauche quitte l'UPA", confusion=True),
    C('IN', 'crise de coalition', '2012-09-18', AC, "Le TMC quitte l'UPA"),
    C('IN', 'dette', '2020-06-01', AC, "Moody's : Baa3", confusion=True),
    D('IN', 'peuple', '2004-05-13', None, 'Désaveu surprise de la NDA'),
    D('IN', 'peuple', '2011-04-05', None, "Grève de la faim d'Anna Hazare"),
    D('IN', 'peuple', '2014-05-16', None, "Désaveu de l'UPA"),
    D('IN', 'representants', '2018-07-18', None, 'Première motion de censure contre Modi (admission)'),
    D('IN', 'peuple', '2019-12-10', None, 'Manifestations contre la loi sur la citoyenneté'),
    D('IN', 'peuple', '2020-11-26', None, 'Marche des agriculteurs sur Delhi'),
    D('IN', 'representants', '2023-07-26', None, 'Motion de censure (Manipur), admission'),
    D('IN', 'peuple', '2024-06-04', None, 'Le BJP perd la majorité absolue'),
    # Chine
    C('CN', 'purge', '2012-02-06', None, 'Wang Lijun au consulat américain de Chengdu'),
    C('CN', 'purge', '2014-07-29', None, 'Enquête contre Zhou Yongkang'),
    C('CN', 'dette', '2017-05-24', None, "Moody's : A1"),
    C('CN', 'dette', '2017-09-21', None, 'S&P : A+'),
    C('CN', 'purge', '2023-07-25', None, 'Qin Gang démis'),
    C('CN', 'purge', '2023-10-24', None, 'Li Shangfu démis'),
    C('CN', 'dette', '2025-04-03', None, 'Fitch : A', confusion=True),
    C('CN', 'purge', '2025-10-17', None, 'He Weidong et huit généraux exclus'),
    C('CN', 'purge', '2026-01-24', None, 'Enquête contre Zhang Youxia et Liu Zhenli'),
    D('CN', 'peuple', '1999-04-25', None, 'Falun Gong à Zhongnanhai'),
    D('CN', 'peuple', '2022-07-10', None, 'Déposants des banques rurales du Henan'),
    D('CN', 'peuple', '2022-11-26', None, '« Feuilles blanches »'),
    # Hong Kong
    C('HK', 'chute', '2005-03-10', None, 'Démission de Tung Chee-hwa'),
    C('HK', 'mise sous tutelle', '2014-08-31', None, 'Décision du Comité permanent sur 2017'),
    C('HK', 'mise sous tutelle', '2020-05-21', AC, 'Annonce de la loi de sécurité nationale'),
    C('HK', 'chute', '2020-11-11', None, 'Quatre élus destitués'),
    C('HK', 'mise sous tutelle', '2021-03-11', None, '« Patriotes seulement »'),
    D('HK', 'peuple', '2003-07-01', None, "500 000 manifestants contre l'article 23"),
    D('HK', 'peuple', '2014-09-22', None, 'Grève des étudiants (parapluies)'),
    D('HK', 'peuple', '2016-02-08', None, 'Émeute de Mong Kok'),
    D('HK', 'peuple', '2019-06-09', None, "Un million de manifestants contre la loi d'extradition"),
    D('HK', 'peuple', '2019-11-24', None, 'Élections de district'),
    # Turquie
    C('TR', 'crise au sommet', '2001-02-19', None, 'Querelle Sezer-Ecevit'),
    C('TR', 'dissolution', '2002-07-07', None, 'Bahçeli exige des élections anticipées'),
    C('TR', 'coup', '2007-04-27', '23:20', '« E-mémorandum » de l\'armée'),
    C('TR', 'crise constitutionnelle', '2008-03-14', '16:30', "Demande de fermeture de l'AKP"),
    C('TR', 'crise gouvernementale', '2013-12-17', None, 'Rafle anticorruption'),
    C('TR', 'chute', '2015-08-18', AC, 'Davutoğlu rend son mandat'),
    C('TR', 'chute', '2016-05-05', None, 'Davutoğlu poussé au départ'),
    C('TR', 'coup', '2016-07-15', AC, "Tentative de coup d'État"),
    C('TR', 'dette', '2017-01-27', AC, 'Fitch : BB+'),
    C('TR', 'election contestee', '2019-05-06', AC, "Annulation de l'élection d'Istanbul"),
    C('TR', 'dette', '2019-06-14', AC, "Moody's : B1"),
    C('TR', 'dette', '2020-09-11', AC, "Moody's : B2"),
    D('TR', 'peuple', '2013-05-28', None, 'Gezi'),
    D('TR', 'peuple', '2015-06-07', None, "L'AKP perd la majorité absolue"),
    D('TR', 'peuple', '2019-03-31', None, "Municipales : l'AKP perd Ankara et Istanbul"),
    D('TR', 'peuple', '2019-06-23', None, "Istanbul rejouée : victoire d'İmamoğlu"),
    D('TR', 'peuple', '2024-03-31', None, 'Le CHP premier parti du pays'),
    D('TR', 'peuple', '2025-03-19', None, "Soulèvement après l'arrestation d'İmamoğlu"),
    D('TR', 'peuple', '2025-09-07', None, "Manifestations après la mise sous administrateur du CHP d'Istanbul"),
    D('TR', 'peuple', '2026-05-26', None, "Rassemblement d'Izmir après l'éviction de la direction du CHP"),
    # Taïwan
    C('TW', 'crise constitutionnelle', '2000-10-27', AC, 'Arrêt de la 4e centrale nucléaire'),
    C('TW', 'election contestee', '2004-03-19', AC, 'Coups de feu sur Chen Shui-bian, résultat contesté'),
    C('TW', 'budget', '2025-01-21', None, 'Budget 2025 coupé et gelé'),
    D('TW', 'peuple', '2000-03-18', None, 'Alternance : le KMT perd la présidence'),
    D('TW', 'representants', '2006-06-27', None, 'Motion de révocation de Chen'),
    D('TW', 'peuple', '2006-08-12', None, 'Campagne des « Chemises rouges »'),
    D('TW', 'peuple', '2014-03-18', AC, 'Tournesols'),
    D('TW', 'peuple', '2014-11-29', None, 'Déroute du KMT aux locales'),
    D('TW', 'peuple', '2016-01-16', None, 'Alternance : Tsai élue'),
    D('TW', 'peuple', '2018-11-24', None, 'Déroute du DPP aux locales'),
    D('TW', 'peuple', '2024-01-13', None, 'Le DPP perd la majorité au Parlement'),
    D('TW', 'peuple', '2024-05-17', None, '« Oiseaux bleus »'),
    D('TW', 'peuple', '2025-07-26', None, '« Grand rappel » (défiance envers le DPP)'),
    D('TW', 'representants', '2025-12-26', None, 'Destitution de Lai engagée'),
    # Kazakhstan (séries : Halyk Bank et Kazatomprom, cotées à Londres)
    C('KZ', 'dette', '2016-02-17', None, 'S&P : BBB-'),
    C('KZ', 'chute', '2019-03-19', '19:00', 'Démission de Nazarbaïev'),
    C('KZ', 'chute', '2022-01-05', None, 'Démission du gouvernement'),
    D('KZ', 'peuple', '2011-05-26', None, "Grève d'Ozenmunaigas à Janaozen"),
    D('KZ', 'peuple', '2016-04-24', None, 'Atyraou, contre le code foncier'),
    D('KZ', 'peuple', '2019-06-09', None, 'Manifestations le jour de la présidentielle'),
    D('KZ', 'peuple', '2022-01-02', None, 'Janaozen, contre le prix du GPL'),
    # Crises interétatiques
    IS(('IN', 'PK'), '1999-05-26', None, 'Kargil : premières frappes aériennes indiennes'),
    IS(('IN', 'PK'), '2001-12-13', None, 'Attentat contre le Parlement'),
    IS(('IN', 'PK'), '2002-05-14', None, 'Kaluchak'),
    IS(('IN', 'PK'), '2008-11-26', AC, 'Attentats de Bombay', confusion=True),
    IS(('IN', 'PK'), '2016-09-18', None, "Attentat d'Uri"),
    IS(('IN', 'PK'), '2019-02-14', None, 'Attentat de Pulwama'),
    IS(('IN', 'PK'), '2023-01-27', None, "Demande de modifier le traité de l'Indus (publiée)"),
    IS(('IN', 'PK'), '2025-04-22', None, 'Attentat de Pahalgam'),
    IS(('IN', 'CN'), '2017-06-26', None, 'Doklam'),
    IS(('IN', 'CN'), '2020-05-10', None, 'Accrochages du lac Pangong (reconnus)'),
    IS(('IN', 'CN'), '2020-06-16', None, 'Galwan'),
    IS(('IN', 'CN'), '2022-12-12', None, 'Tawang'),
    IS(('CN', 'US'), '2001-04-01', None, "Collision de l'EP-3"),
    IS(('CN', 'JP'), '2005-04-09', None, 'Manifestations antijaponaises (manuels)'),
    IS(('CN', 'JP'), '2012-09-10', None, 'Achat des Senkaku annoncé'),
    IS(('CN', 'PH'), '2016-07-12', None, 'Sentence arbitrale, mer de Chine méridionale'),
    IS(('CN', 'US'), '2023-02-04', None, 'Ballon abattu'),
    IS(('CN', 'PH'), '2024-06-17', None, 'Récif Second Thomas'),
    IS(('CN', 'JP'), '2025-11-14', AC, 'Pékin déconseille le Japon'),
    IS(('TR', 'RU'), '2015-11-24', None, 'Su-24 russe abattu'),
    IS(('TR', 'US'), '2018-08-01', None, 'Sanctions (affaire Brunson)'),
    IS(('TR', 'SY', 'US'), '2019-10-09', None, '« Source de paix »'),
    IS(('TR', 'SY', 'RU'), '2020-02-27', AC, 'Idlib : 33 soldats turcs tués', confusion=True),
    IS(('TR', 'US'), '2020-12-14', None, 'Sanctions CAATSA'),
    IS(('TW', 'CN'), '1999-07-09', None, '« Relations d\'État à État »'),
    IS(('TW', 'CN'), '2005-03-14', None, 'Loi anti-sécession'),
    IS(('TW', 'CN'), '2022-08-02', None, 'Visite de Pelosi'),
    IS(('TW', 'CN'), '2023-04-08', None, '« Joint Sword »'),
    IS(('TW', 'CN'), '2024-05-23', None, '« Joint Sword 2024A »'),
    IS(('TW', 'CN'), '2024-10-14', None, '« Joint Sword 2024B »'),
    IS(('TW', 'CN'), '2025-04-01', None, '« Strait Thunder 2025A »'),
    IS(('TW', 'CN'), '2025-12-29', None, '« Justice Mission 2025 »'),
)

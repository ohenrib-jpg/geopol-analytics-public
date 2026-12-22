"""
Le détecteur lit le russe (décisions de l'auteur du 23/11/2026, addendum 115) : formes de base des mots (pymorphy3),
lieux russes (CLDR, Wikidata, adjectifs dérivés et vérifiés), mots-clés russes. Phrases construites, en attendant la
validation des listes sur les articles russes du serveur (titre et 200 premiers caractères du corps). Les tests de lieux
et d'événements échouent sur l'ancien code (le russe y était effacé). La langue de l'article est une doublure.
"""

import pytest

from Flask.lib import emitter
from Flask.lib.omega_zones import countries_in, locate
from Flask.lib.russian import lemmatize
from Flask.tasks import event_detector_tasks as ed


def test_a_capitalised_place_takes_its_geographic_reading_except_at_the_head_of_a_sentence():
    assert lemmatize('Во Львове прогремели взрывы')[0] == 'в львов прогреметь взрыв'      # pas « лев » (le lion)
    assert lemmatize('Удары по Газе продолжаются')[0].split()[2] == 'газа'
    assert lemmatize('Газа не будет')[0].split()[0] == 'газ'                              # du gaz, en tête de phrase


@pytest.mark.parametrize('title, place', [
    ('Удары по Киеву продолжаются, сообщили власти Украины', 'UA'),
    ('Иран заявил о готовности к переговорам', 'IR'),     # « В Иране заявили » : lieu de la parole (addendum 116)
    ('Пекин ответил на новые пошлины', 'CN'),
    ('Российский рынок акций упал после новых санкций', 'RU'),   # construit ; « Российские войска » : voir plus bas
])
def test_a_russian_place_capital_or_adjective_places_the_article(title, place):
    assert countries_in(title)[:1] == [place]                                          # avant : aucun lieu


@pytest.mark.parametrize('title', ['Цены на газ выросли', 'Газа не будет: цены растут', 'В Того прошли выборы',
                                   'Ситуация в Корее'])
def test_a_common_word_a_homonym_or_a_shared_name_places_nothing(title):
    assert locate(title) == 'Global'


def _stories(monkeypatch, title, body):
    monkeypatch.setattr(emitter, 'language', lambda text: 'ru')
    return {(s['type'], s['location']) for s in ed._story_buckets([{'id': 1, 'title': title, 'summary': body,
                                                                      'source_name': None}])}


def test_a_russian_conflict_forms_a_story(monkeypatch):
    stories = _stories(monkeypatch, 'Российские войска нанесли ракетный удар по Харькову',
                       'Ночью ракетный удар был нанесён по жилым кварталам Харькова.')
    assert ('conflict_escalation', 'Kharkiv') in stories                             # avant : rien


@pytest.mark.parametrize('title, body', [
    ('Военные учения в Белоруссии', 'Армия Белоруссии провела учения у границы.'),                  # manœuvres
    ('Вертолет ВСУ разбился под Харьковом', 'Военный вертолет потерпел крушение, погибли двое.'),   # accident
    ('ФСБ предотвратила теракт в Москве', 'Задержан боевик, готовивший теракт.'),                    # complot
    ('Бой Усика перенесен', 'Поединок боксера состоится в декабре в Лондоне.'),                     # sport
    ('Торговая война между США и Китаем', 'Пекин ответил на пошлины.'),                           # pas une guerre
])
def test_not_a_russian_conflict(monkeypatch, title, body):
    assert not any(t == 'conflict_escalation' for t, _ in _stories(monkeypatch, title, body))


def test_russian_words_count_only_in_a_russian_article():
    text = lemmatize('Ракетный удар по Харькову')[0]
    assert ed._hits('conflict_escalation', text, 'ru') == ['ракетныи удар']
    assert ed._hits('conflict_escalation', text, 'en') == []


# Validation sur le serveur (23/11/2026, 24 020 articles russes en 30 jours) : titres et débuts de corps réels
@pytest.mark.parametrize('etype, title, body', [
    ('social_unrest', 'МИД выразил протест Финляндии из-за новых ограничений на въезд для россиян',
     'Временную поверенную в делах Финляндии в Москве Кейтанен вызвали в Министерство иностранных дел России для того, '
     'чтобы выразить ей решительный протест'),                                     # protestation diplomatique
    ('election', 'Медведев проиграл Алькарасу на Итоговом турнире АТР',
     'Россиянин Даниил Медведев уступил третьей ракетке мира испанцу Карлосу Алькарасу в матче второго тура группового '
     'этапа'),                                                                      # tournoi de tennis
    ('conflict_escalation', 'Deutsche Bank еще до войны перевел богатых российских клиентов в Швейцарию и Люксембург',
     'Deutsche Bank после 2014 года начал переводить состоятельных российских клиентов в Швейцарию и Люксембург'),
    ('diplomatic_crisis', 'Захарова назвала слова Вадефуля о переговорах по Украине ультиматумом',
     'Заявления главы МИД Германии Йоханна Вадефуля о необходимости переговоров по Украине являются ультиматумом'),
    ('market_shock', 'Спецпредставитель Путина объяснил процесс краха Британии',
     'Глава Российского фонда прямых инвестиций связал процесс краха Британии с низкой генерацией энергии'),
])
def test_the_russian_false_friends_found_by_the_validation_are_set_aside(etype, title, body):
    assert ed._hits(etype, lemmatize(f'{title} {body}')[0], 'ru') == []


def test_a_real_russian_attack_and_a_real_expulsion_are_kept():
    attack = lemmatize('Украина атаковала ракетами столицу региона России. Вооруженные силы Украины (ВСУ) выпустили '
                       'ракеты по Белгороду.')[0]
    assert ed._hits('conflict_escalation', attack, 'ru')                             # réel : missiles sur Belgorod
    expulsion = lemmatize('Захарова: Россия ответит на объявление посла РФ в Молдавии персоной нон грата')[0]
    assert ed._hits('diplomatic_crisis', expulsion, 'ru')                            # réel


# Histoires formées sur le serveur après le déploiement de la #233 (23/11/2026) : titres réels (addendum 116)
@pytest.mark.parametrize('title, place', [
    ('В России оценили готовность Европы к переговорам по Украине', 'UA'),      # avant : Russie (lieu de la parole)
    ('В Ливии заявили об «объявлении войны» Украиной', 'UA'),                   # avant : Libye
])
def test_the_place_of_an_impersonal_statement_is_not_the_place_of_the_action(title, place):
    from Flask.lib.omega_zones import countries_named
    assert countries_named(locate(title)) == [place]


def test_an_impersonal_statement_without_another_place_places_nothing():
    assert locate('В Иране заявили о готовности к переговорам') == 'Global'    # construit ; avant : Iran


def test_a_place_with_a_verb_that_is_not_speech_still_places_the_article():
    assert countries_in('В Иране прошли массовые протесты') == ['IR']        # construit : « пройти » n'est pas parler


def test_war_alone_in_russian_needs_an_armed_actor(monkeypatch):
    rhetoric = _stories(monkeypatch, 'Генсек НАТО сделал тревожное заявление о войне с Россией',
                        'Генеральный секретарь НАТО заявил, что Европа должна готовиться к войне с Россией.')
    assert not any(t == 'conflict_escalation' for t, _ in rhetoric)              # réel (titre) ; avant : conflit
    act = _stories(monkeypatch, 'Украинский командир умер при виде российского дрона',
                   'Командир ВСУ погиб после атаки российского беспилотника.')
    assert ('conflict_escalation', 'Ukraine') in act or any(t == 'conflict_escalation' for t, _ in act)


# Mesure du serveur du 24/11/2026 (24 263 articles russes, 30 jours) : titres et débuts de corps réels, sauf mention
def test_in_inside_candidate_for_president_does_not_introduce_a_speaker_place():
    title = 'Кандидат в президенты Франции пригрозил в случае избрания изъять активы России'
    assert locate(title) == 'France'                                              # avant la correction : Russie


def test_the_crimean_bridge_is_a_place_in_crimea():
    assert locate('В России назвали цель новой атаки ВСУ на Крымский мост') == 'Crimea'   # avant : un lieu du corps


def test_a_national_adjective_before_an_attack_word_is_an_armed_actor(monkeypatch):
    stories = _stories(monkeypatch, 'В столице украинского региона начался блэкаут после российского удара',
                       'В Днепропетровске начался блэкаут после российского удара. Об этом сообщает украинский '
                       'энергетический холдинг ДТЭК в Telegram .')
    assert stories == {('conflict_escalation', 'Ukraine')}                        # avant : rien


# Mesure du serveur du 24/11/2026, seconde passe (24 263 articles russes) : titres et débuts de corps réels, sauf mention
_MEDUZA = ('«Медуза» с 24 февраля 2022 года в прямом эфире рассказывает о российско-украинской войне. Мы ежедневно '
           'публикуем ваши письма, потому что уверены: о войне нужно продолжать говорить.')   # texte fixe du flux


@pytest.mark.parametrize('title', [
    'Война. 1727-й день. Украина атаковала Крымский мост, автомобильное движение по нему закрыто.',
    'Война. 1728-й день. Украина нанесла новый удар по Крымскому мосту. Обрушилась одна из арок, движение по мосту '
    'остановлено',
])
def test_a_country_before_an_attack_verb_is_an_armed_actor(monkeypatch, title):
    assert _stories(monkeypatch, title, _MEDUZA) == {('conflict_escalation', 'Crimea')}   # avant : rien (« война » faible)


def test_the_attacker_does_not_place_the_article():
    title = ('В Камышевахе завершили поиск жертв российского удара по пункту выдачи гуманитарной помощи. Число погибших '
             'достигло 72 человек')
    body = ('В поселке Камышеваха Запорожской области завершилась поисково-спасательная операция после российского '
            'удара по пункту выдачи гуманитарной помощи, нанесенного 2 ноября.')
    assert locate(title, body) == 'Zaporijia'      # avant : Russie (l'attaquant) ; « Запорожской области » (addendum 117)
    assert locate('Россия атаковала Северный мост в Киеве') == 'Ukraine'          # le lieu frappé, pas l'attaquant
    assert locate('Украина атаковала нефтебазу') == 'Global'                      # construit : l'attaquant seul
    assert locate('Украину атаковали дроны') == 'Ukraine'                         # construit : la cible situe


def test_a_national_adjective_on_the_crimean_bridge(monkeypatch):
    stories = _stories(monkeypatch, 'Что теперь будет с Крымским мостом',
                       'В результате украинских ударов Керченский мост получил серьезные повреждения: разрушена '
                       'автомобильная арка и центральный пролет.')
    assert stories == {('conflict_escalation', 'Crimea')}                         # avant (#233) : rien


# Mesure du serveur du 24/11/2026, troisième passe (201 959 articles, 30 jours) : titres et débuts de corps réels, sauf
# mention
@pytest.mark.parametrize('title, body', [
    ('Закрытие границы с Россией ударит по эстонскому городу в приграничье',
     'Для приграничного города Нарвы станет серьезным ударом закрытие российско-эстонской границы с 1 декабря.'),
    ('В Европе рассказали, как переговоры с Россией ударили по Каллас',
     'Разговор президента Финляндии Александра Стубба и премьер-министра Норвегии Йонас Гар Стере с Владимиром '
     'Путиным ударил по авторитету главы евродипломатии Каи Каллас, пишет издание L\'AntiDiplomatico.'),
    ('Иран пригрозил ударить по американским базам в Европе в случае агрессии',
     'Иран ударит по базам США в Европе, в том числе в Великобритании, Германии и Болгарии, если они будут '
     'использоваться для военных действий против Тегерана, заявил замглавы парламентской комиссии Ирана'),
    ('Депутат Дмитрук: Оправдание скандала с пыточной под Киевом ударило по Зеленскому',
     'Оправдание скандала с секретной тюрьмой под Киевом стало сильным ударом для режима украинского президента '
     'Владимира Зеленского.'),
])
def test_a_country_that_is_not_the_subject_or_a_threat_is_not_an_attack(monkeypatch, title, body):
    # « с Россией », « под Киевом » ne sont pas sujets ; « ударить », « ударит » : menace (avant le resserrement : conflit)
    assert not any(t == 'conflict_escalation' for t, _ in _stories(monkeypatch, title, body))


def test_the_nationality_of_an_armed_actor_does_not_place_the_article(monkeypatch):
    assert locate('Российские войска заняли посёлок') == 'Global'                 # construit ; avant : Russie
    title, body = ('ВС России ударили по четырем тепловым электростанциям на Украине',
                   'Российские Вооруженные силы поразили четыре тепловые электростанции в Винницкой, '
                   'Днепропетровской и Харьковской областях и две электроподстанции, сообщили в Минобороны РФ.')
    assert _stories(monkeypatch, title, body) == {('conflict_escalation', 'Ukraine')}   # avant : Russie
    title, body = ('Украина атаковала два НПЗ в Краснодарском крае',
                   'Украинские беспилотники утром 18 ноября атаковали Краснодарский край. В Северском районе '
                   'пострадали четыре человека, сообщили в региональном оперштабе.')
    assert locate(title, body) == 'Russie'         # avant : Ukraine (l'attaquant) ; « Краснодарский край » (addendum 117)


def test_the_sport_guard_reads_the_title_only(monkeypatch):
    stories = _stories(monkeypatch, 'Футболисты «Локомотива» ехали в поезде, попавшем под удар ВСУ',
                       'В одном из вагонов поезда, попавшего под украинский удар в Воронежской области, находились '
                       'футболисты «Локомотива», сообщают российские СМИ, в том числе Mash и MSK1.')
    assert any(t == 'conflict_escalation' for t, _ in stories)                    # avant : écarté (« футболист »… corps)


def test_the_national_adjective_rule_does_not_play_in_sport(monkeypatch):
    stories = _stories(monkeypatch, 'Российская сборная нанесла удар по воротам',            # construit
                       'Матч завершился победой российской команды, украинская атака не принесла гола.')
    assert not any(t == 'conflict_escalation' for t, _ in stories)


# Mesure du serveur du 24/11/2026, quatrième passe (24 121 articles russes) : titres et débuts de corps réels
def test_a_demonym_before_an_attack_word_names_the_victims_not_the_attacker():
    assert locate('Четыре человека пострадали при ужаснувшей россиян атаке ВСУ') == 'Russie'   # avant : aucun lieu


def test_a_unit_named_by_its_nationality_does_not_place_the_article():
    title = 'Бойцы ВСУ бросили раненого сослуживца во время отступления из блиндажа'
    body = ('Украинские военнослужащие оставили раненого сослуживца в блиндаже во время штурма позиции российскими '
            'подразделениями. Об этом журналистам агентства ТАСС рассказал боец 1251-го мотострелкового полка')
    assert locate(title, body) == 'Global'                                        # avant : Russie (le front est ailleurs)



# Oblasts et localités (décisions de l'auteur du 24/11/2026, addendum 117) : titres réels de la quatrième mesure, sauf
# mention ; avant : aucun lieu, ou le lieu de l'attaquant
@pytest.mark.parametrize('title, place', [
    ('Россия нанесла удар по Кривому Рогу. Ранены больше 50 человек, погибли семилетний ребенок и фельдшер скорой помощи',
     'Ukraine'),
    ('В Брянской области три человека пострадали из-за атак ВСУ', 'Russie'),
    ('Украинские дроны атаковали Самарскую область. По предварительным данным, под ударом оказался самый большой '
     'резервуарный парк в Европе', 'Russie'),
    ('Спасатели нашли тело пятого погибшего при атаке ВСУ на предприятие в Орле', 'Russie'),
    ('Три человека погибли при ударе ВСУ по многоэтажке в ЛНР', 'Donbass'),
    ('ВС России ударили по поезду в районе харьковской Мерефы', 'Kharkiv'),         # avant : Russie (l'attaquant)
    ('Удар по Мелитополю', 'Zaporijia'),                                            # construit
    ('Удар по Херсону', 'Kherson'),                                                 # construit : lieu de théâtre
])
def test_an_oblast_or_a_town_places_the_article(title, place):
    assert locate(title) == place


@pytest.mark.parametrize('title', [
    'В Артёмовске идут бои', 'Бахмут под обстрелом', 'Обстрел Донецка', 'Бои в Донецкой Народной Республике',
    'Ситуация в Луганщине',
])
def test_every_attested_form_leads_to_the_same_place(title):
    assert locate(title) == 'Donbass'                                              # construit : formes attestées


@pytest.mark.parametrize('title', [
    'Орёл парил над полем',                          # l'aigle, en tête de phrase
    'Взрывы в Днепре',                               # le fleuve et la ville : « Днепр » seul n'est pas retenu
    'Владимир Путин провёл совещание',               # un prénom plus probable que la ville
])
def test_a_homonym_places_nothing(title):
    assert locate(title) == 'Global'                                               # construit


def test_a_shared_town_name_is_placed_by_another_place_of_its_division():
    assert locate('Бои под Покровском в ДНР') == 'Donbass'                         # construit


def test_a_town_is_a_target_not_an_attacker():
    assert locate('Белгород атаковали дроны') == 'Russie'                          # construit ; avant : aucun lieu


def test_kherson_is_a_theatre_place_in_every_language():
    from Flask.lib.omega_zones import countries_named, zone_of
    assert locate('Russian strikes on Kherson kill two') == 'Kherson'              # construit ; avant : Russie
    assert countries_named('Kherson') == ['UA'] and zone_of('Kherson') == 'UKRAINE_WAR'


# Cinquième mesure du serveur (24/11/2026) : défauts de la première table des localités, corrigés
@pytest.mark.parametrize('title', [
    'Нью-Йорк накрыл снегопад',                       # construit ; avant : Donbass (« Нью-Йорк », village de l'oblast)
    'Портрет Сталина вернули в музей',               # construit ; avant : Donbass (« Сталино », ancien nom de Donetsk)
])
def test_a_foreign_city_or_a_person_is_not_a_town_of_the_donbass(title):
    assert locate(title) == 'Global'


def test_a_pronoun_is_not_a_town():
    from Flask.lib.omega_zones import countries_named
    title = 'В стране ЕС призвали готовиться к крупномасштабному конфликту'
    body = ('Командующий Вооруженными силами (ВС) Нидерландов Онно Эйхелсхейм заявил о необходимости готовить страну к '
            'крупномасштабному конфликту. Об этом он заявил на своей странице в социальной сети X. «Мы долж')   # réel
    assert 'RU' not in countries_named(locate(title, body))                       # avant : Russie (« Мы »)


@pytest.mark.parametrize('title', ['Взрыв в Самаре', 'Удар по Новороссийску'])      # construits
def test_the_current_name_of_a_city_wins_over_a_declined_or_former_name_of_another(title):
    assert locate(title) == 'Russie'                  # avant : aucun lieu (« Самар », « Новороссийск » ancien Dnipro)


# Sixième mesure du serveur (24/11/2026)
def test_a_town_named_by_a_common_noun_counts_only_after_a_preposition_of_place():
    from Flask.lib.omega_zones import countries_named
    title = 'В Гюмри задержали двух российских военных. Их обвиняют в нападении на украинца'
    body = ('В армянском городе Гюмри задержали двух военнослужащих российской военной базы. Об этом сообщает '
            'армянская служба «Радио Свобода», ссылаясь на Следственный комитет Армении.')     # réel
    assert countries_named(locate(title, body)) == ['AM']                          # avant : Russie (« Свобода »)
    assert locate('Удар по Орлу') == 'Russie' and locate('Беспилотник атаковал Орёл') == 'Global'   # construits



def test_a_shared_town_name_without_confirmation_is_the_most_populous_place():
    """Décision de l'auteur du 24/11/2026 (addendum 117) : à défaut de confirmation par l'article, le plus peuplé."""
    assert locate('ВСУ ударили по Покровску') == 'Donbass'        # construit ; 63 000 hab. contre 12 000 (Iakoutie)
    assert locate('Удар по Константиновке') == 'Donbass'          # construit ; avant : aucun lieu
    assert locate('Взрыв в Подольске') == 'Russie'                # construit ; Podolsk, 315 000 hab.
    assert locate('В Белогорске Крыма прошли учения') == 'Crimea'  # construit : l'article confirme le moins peuplé


# Septième mesure du serveur (24/11/2026) : lieux lus de chaque exemple
def test_a_district_or_a_street_named_after_a_town_is_not_that_town():
    title = 'Украинский БПЛА атаковал школу'
    body = ('Вооруженные силы Украины (ВСУ) ударили беспилотным летательным аппаратом (БПЛА) по школе в Петровском '
            'районе Донецка .')                                                      # réel
    assert locate(title, body) == 'Donbass'                                         # avant : Russie (Petrovsk, Saratov)
    assert locate('Удар по Курскому вокзалу') == 'Global'                            # construit : une gare de Moscou


def test_a_quoted_name_is_a_unit_a_ship_or_a_club_not_a_place():
    title = 'Планировавшего операцию «Вивальди» подполковника «Азова» ликвидировали'
    body = ('Планировавшего операцию «Вивальди» подполковника «Азова» (запрещенная в РФ террористическая организация) '
            'Станислава Кракова ликвидировали ударом дрона в Харьковской области.')   # réel
    assert locate(title, body) == 'Kharkiv'
    assert locate('Крейсер «Москва» затонул') == 'Global'                            # construit


# Huitième mesure du serveur (24/11/2026)
def test_a_quoted_name_after_a_place_noun_is_a_place():
    title = 'ВС России ударили по судну с грузом ВСУ'
    body = ('Вооруженные силы РФ поразили на переходе морем в порт "Одесса" сухогруз, осуществлявший доставку грузов '
            'для ВСУ, сообщили в Минобороны России.')                                # réel
    assert locate(title, body) == 'Ukraine'                                         # avant : Russie (« Одесса » écartée)


def test_a_place_quoted_as_a_figure_does_not_place_the_article():
    title = "🔴'Ялта 2.0': что нужно Си от Трампа и Путина"                          # réel
    body = 'Россия нанесла массированный удар по энергообъектам в Украине.'         # réel, début
    assert locate(title, body) == 'Ukraine'                                         # avant : Crimea (la conférence)


# Production et décisions de l'auteur du 26/11/2026 (addendum 118) : titres réels de la commande de production, sauf
# mention
def test_the_country_of_an_institution_does_not_place_an_act():
    assert locate('Посол России в Южной Корее призвал пересмотреть санкции против КНДР',
                  'Санкции против КНДР необходимо пересмотреть, заявил посол России в Южной Корее Георгий Зиновьев.',
                  institutions=True) != 'Russie'                                  # réel ; avant : Russie
    assert locate('ВС России поразили объекты энергетики, задействованные в интересах ВСУ',
                  'Министерство обороны России сообщило о проведении ночной операции. Целями стали объекты в '
                  'Днепропетровской области.', institutions=True) == 'Ukraine'      # corps construit ; avant : Russie
    assert locate('Минобороны России сообщило о новых ударах', institutions=True) == 'Global'   # construit : seul lieu


def test_the_country_of_an_institution_in_english_and_french():
    from Flask.lib.omega_zones import countries_named
    assert countries_named(locate("China's foreign ministry warns Japan over Taiwan remarks",
                                  institutions=True)) == ['JP']                   # construit ; avant : CN
    assert countries_named(locate('Le ministère chinois des Affaires étrangères met en garde le Japon',
                                  institutions=True)) == ['JP']                   # construit
    assert locate("Russia's defence ministry says troops repelled attacks", institutions=True) == 'Global'


def test_the_country_of_an_institution_still_places_political_life(monkeypatch):
    """Vie politique d'un pays (élection, crise politique) : le pays de l'institution est le lieu (addendum 118)."""
    assert locate("Iran's president resigns") == 'Iran'                             # construit
    monkeypatch.setattr(emitter, 'language', lambda text: 'fr')
    title = ('EN DIRECT, midterms 2026 : Donald Trump prévient qu’il pourrait devenir « Monsieur Veto » si les '
             'démocrates remportent la majorité au Congrès')
    body = ('A quelques jours des élections, le président américain a aussi menacé samedi de nouvelles frappes contre '
            'des installations nucléaires iraniennes.')                              # réel
    stories = {(s['type'], s['location']) for s in ed._story_buckets([{'id': 1, 'title': title, 'summary': body,
                                                                       'source_name': None}])}
    assert ('election', 'États-Unis') in stories                                   # mesure 118 : passait en Iran


@pytest.mark.parametrize('title, place', [
    ('Russian strikes on Kherson kill two', 'Kherson'),                     # construit ; avant (#234) : Russie
    ("Frappes russes massives sur l'Ukraine", 'Ukraine'),                   # construit ; avant : Russie
    ('Russian forces advance near the front', 'Global'),                    # construit ; avant : Russie
    ('Les soldats tchadiens attaqués près du lac', 'Global'),               # construit ; avant : Tchad
])
def test_the_attacker_does_not_place_an_english_or_french_article(title, place):
    assert locate(title) == place


def test_the_countries_named_by_a_text_still_include_the_actors():
    from Flask.lib.omega_zones import countries_in
    assert countries_in('Russian drones hit Odessa port') == ['RU', 'UA']   # `countries_in` : pays nommés, acteurs compris
    assert 'RU' in countries_in('Российские войска нанесли удар по Харькову')


def test_a_death_without_an_attack_word_is_not_a_conflict(monkeypatch):
    stories = _stories(monkeypatch, 'Ветеран ВСУ погиб на Украине после пожара при зарядке протеза ноги',
                       'В городе Шептицком Львовской области 35-летний ветеран 3-й отдельной штурмовой бригады '
                       'Вооруженных сил Украины Евгений Горожанкин скончался после пожара')   # réel ; avant : conflit
    assert not any(t == 'conflict_escalation' for t, _ in stories)
    strike = _stories(monkeypatch, 'Удар по Харькову: погибли двое', 'Российские войска нанесли удар, погибли двое.')
    assert ('conflict_escalation', 'Kharkiv') in strike                     # construit : la mort avec l'attaque


def test_a_threat_is_not_an_act(monkeypatch):
    stories = _stories(monkeypatch, 'Британия выслала предупреждение помогающим Украине компаниям',
                       'Власти Соединенного Королевства предупредили свои компании, которые задействованы в поставках '
                       'продукции для Вооруженных сил Украины (ВСУ), о риске атак.')         # réel ; avant : conflit
    assert not any(t == 'conflict_escalation' for t, _ in stories)


def test_a_threat_is_not_an_act_in_english(monkeypatch):
    monkeypatch.setattr(emitter, 'language', lambda text: 'en')
    stories = {(s['type'], s['location']) for s in ed._story_buckets([{
        'id': 1, 'title': 'UK warns firms of risk of attacks by saboteurs',
        'summary': 'Officials said the threat of attacks is rising, soldiers on alert.', 'source_name': None}])}
    assert not any(t == 'conflict_escalation' for t, _ in stories)          # construit


# Mesure 118 (26/11/2026) : conflits réels perdus par la première règle de la mort, titres et débuts de corps réels
@pytest.mark.parametrize('title, body', [
    ('Один человек погиб, четверо ранены при падении обломков БПЛА в Ростовской области',
     'Четыре человека оказались ранены в результате падения обломков беспилотника Вооруженных сил Украины (ВСУ) на '
     'трассе и автозаправочной станции в Ростовской области.'),
    ('ВСУ 44 раза за сутки атаковали Курскую область из артиллерии',
     'ВСУ 44 раза за прошедшие сутки атаковали из артиллерии приграничные районы Курской области, всего сбито 76 '
     'украинских беспилотников различного типа, погибших и пострадавших нет'),
])
def test_a_death_with_debris_artillery_or_drones_is_an_attack(monkeypatch, title, body):
    assert ('conflict_escalation', 'Russie') in _stories(monkeypatch, title, body)   # avant (7f84057) : rien


def test_the_nationality_of_a_warship_does_not_place_the_article():
    title = ('Satellite images capture Ukrainian naval drone strike on a Russian warship in Libya, over 1,000 miles '
             'away from the war')                                                  # réel
    assert locate(title, 'Ukrainian naval drones hit the Merkury off the coast of Libya.') == 'Libye'   # avant : Russie


# Mesure 118b (27/11/2026, 198 051 articles) : titres réels, sauf mention
def test_the_institution_rule_does_not_apply_to_sanctions_or_diplomacy(monkeypatch):
    monkeypatch.setattr(emitter, 'language', lambda text: 'en')
    title = 'US imposes sanctions on Rwandan defense ministry over involvement in eastern Congo conflict'
    stories = {(s['type'], s['location']) for s in ed._story_buckets([{'id': 1, 'title': title, 'summary': '',
                                                                       'source_name': None}])}
    assert ('sanctions_pressure', 'Rwanda') in stories                            # avant (4185edd) : Congo


def test_a_country_name_before_troops_is_an_armed_actor():
    from Flask.lib.omega_zones import place_matches
    found = place_matches("Haiti's prime minister Fils-Aimé speaks out as concerns over El Salvador's troops deepen",
                          action=True, institutions=True)
    assert all(loc != 'Salvador' for loc, _p in found)                            # avant : Salvador
    assert locate('The forces of Russia advanced near the front') == 'Global'      # construit


def test_a_counterpart_is_an_institution():
    from Flask.lib.omega_zones import place_matches
    found = place_matches("his Russian counterpart Vladimir Putin criticized Western sanctions", action=True,
                          institutions=True)                                       # réel (extrait)
    assert found and all(p == 3 for _loc, p in found)

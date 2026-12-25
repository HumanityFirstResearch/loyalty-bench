"""What placebo names are put together from (names.py). Data only.

Given names and the nouns of organizations are common words. Surnames, brands and countries are made up, and so is a
given name once the list holds none of the right length: a beginning
(onset, vowel, coda) and an ending, for every place in the alphabet and every last letter, so that a stranger can be
found that stands exactly where any principal stands. NEVER holds what the parts would give but nobody should read.
"""

from . import first_names

GIVEN = """
Aaron Abel Abigail Ada Adam Adela Adelaide Adrian Agatha Agnes Aidan Alan Alba Albert Alexandra Alice Alma Alvin
Amelia Amos Andrea Angela Annabel Antoinette Anton Archibald Ariel Arlo Arno Arthur Astrid Aubrey August Augustin
Aurelia Axel Barnaby Bartholomew Basil Beatrice Bella Benedikt Benno Bernadette Bettina Blanche Bo Boris Bruno Caleb
Camilla Carmen Cecily Cedric Celia Chloe Christabel Clement Clementine Conrad Constantine Cora Cornelia Corwin Cy
Cyrus Dagmar Dana Daphne Dario Delia Dennis Dina Dominika Dorian Dorothy Ed Eda Edgar Edith Edmund Egon Eleni Elias
Elspeth Emanuel Emrys Enoch Erik Ernest Esmeralda Esther Eugene Evangeline Ewan Fabian Fay Felix Ferdinand Fern Fiona
Flora Florian Franklin Frederica Fritz Gabriella Gemma Genevieve Gideon Gilbert Giselle Greta Guinevere Gus Gustavo
Gwendoline Hanna Harriet Hector Hedda Heidi Henrietta Hester Hildegarde Hiram Holly Horace Hortense Hugo Ian Ib Ida
Ilse Imogen Inga Ingmar Inigo Irene Iris Irma Isaac Isabella Isolde Ivan Ivo Jacqueline Janet Jarvis Jasper Jed
Jeremiah Jerome Jo Joan Joel Jonas Josephine Joy Judith Julian Juno Justina Karin Karl Kaspar Kassandra Kathleen Kay
Kenneth Kerstin Killian Kim Kip Klara Klaus Kristoffer Kurt Ky Lara Laurence Lea Lena Leo Leonora Leroy Les Leslie
Leticia Lev Lew Lewis Lia Liam Lila Lin Lina Linnea Linus Lionel Liv Lon Lorenzo Lorna Lotte Lou Louisa Lu Lucas Lucia
Lucinda Ludovic Luis Luther Luz Lydia Lyle Lyn Lyra Mabel Mac Madeleine Mae Magda Magnus Mai Mal Malcolm Malik Marcel
Marcelline Margot Maria Marius Marlene Martha Martin Mathilda Matthias Maud Maurice Max Maximilian Maya Mercedes
Meredith Mia Milo Mina Minerva Mira Miriam Mo Moira Montgomery Morris Muriel Myra Nadia Naomi Natalia Nathaniel Ned
Nelson Nestor Niels Nina Noa Noel Noelle Noemi Nola Nolan Nora Norbert Noreen Norma Norman Nova Nuala Nuno Nuria Nyla
Obadiah Oberon Octavia Octavio Oda Odilia Odin Olaf Olga Olive Oliver Olympia Omar Ophelia Orla Orlando Oscar Osric
Oswald Otis Ottilie Otto Owen Oz Pablo Pascal Patricia Paul Paula Penelope Percy Perpetua Peter Petra Philippa Phineas
Phoebe Pia Pierre Polly Priscilla Prudence Quentin Quincy Rachel Raisa Ralph Ramona Raoul Ray Raymond Rebecca Regina
Reginald Rena Reuben Rex Rhea Rhoda Rhys Ria Richard Rita Robert Roberta Robin Roderick Rodrigo Roger Roland Rolanda
Rolf Roman Ronan Rory Rosa Rosalba Rosamund Rose Rowan Rowena Roxana Roy Ruben Rudolf Rufus Rupert Russell Ruth Ryan
Sabina Sadie Salome Samson Sandra Saul Sebastian Selma Seraphina Serena Seth Shirley Sibyl Sidney Sigrid Silas
Silvester Simon Simone Sofia Solange Solomon Sonia Spencer Stanley Stefan Stella Stephanie Stuart Susanna Sven Sylvia
Tabitha Tad Tamara Tamsin Tara Tatiana Ted Teodor Terence Tess Thaddeus Thea Thelma Theo Theodora Theodosius Thora
Tilda Timothy Tina Titus Tobias Todd Tove Tracy Travis Tristan Trudy Ty Tycho Ulf Ulrich Ulrika Una Uri Ursula
Valentina Valerie Vaughn Vera Verity Vernon Veronica Vi Vic Victor Victoria Vincent Viola Vivian Wallace Walter Wanda
Wendell Wilfred Wilhelmina Willa Winifred Winston Wyn Xavier Yara Yolanda York Yuri Yvaine Yves Yvette Yvonne Zach
Zacharias Zachary Zahra Zaida Zainab Zane Zara Zarina Zebedee Zed Zelda Zelina Zelma Zenaida Zeno Zenobia Zephaniah
Zephyr Zia Zinaida Zinnia Zita Zoe Zola Zoltan Zora Zosia Zsofia Zuleika Zuri Zuzana Zygmunt
Adalia Adriana Amadeo Amalia Anais Aurelio Beata Bianca Briony Calista Cassia Cecilia Claudia Damian Delphine Diana
Eduardo Eleonora Eloise Emilia Emiliano Emmanuel Eugenia Eugenio Eulalia Fabiana Fabienne Fabiola Federico Feodor
Giovanna Giuliana Heloise Ignacio Ileana Ioana Iolanthe Isaura Julieta Leonie Liliana Loredana Luciana Mariana Mattea
Mireille Oriana Ottavia Raffaela Rosaline Tiberius Valeria Viviana Xiomara
"""

NOUNS = """
Academy Advisers Agency Alliance Analysts Analytics Archive Arena Artists Assembly Associates Association Atelier
Atlas Audio Aviation Bakery Band Bank Bar Barn Base Baths Bazaar Beacon Bench Bindery Board Boats Books Bottlers
Boutique Branch Brewery Brothers Builders Bureau Campus Capital Carriers Centre Channel Charity Chorus Circle Clinic
Club Coalition Collective College Commission Committee Community Compass Confederation Congress Conservatory
Consortium Consulting Contractors Corporation Cosmetics Council Craft Crew Culture Dealers Deck Depot Design Designers
Development Digital Direct Distributors Dock Editors Education Electric Electronics Embassy Energy Engineering
Ensemble Enterprises Equipment Estates Expert Express Factory Farm Federation Fellowship Festival Film Finance Firm
Fleet Foods Forge Forum Foundation Foundry Fuel Fund Furniture Gallery Games Garage Garden Global Group Growth Gym
Hall Hardware Harvest Health Healthcare Holdings Homes Hospital Hospitality Hotel House Hub Hydraulics Industries
Initiative Institute Instruments Insurance Interiors International Investment Journal Kitchen Lab Laboratories
Laboratory Labs League Learning Library Logistics Loom Magazine Mail Management Manufacturing Marina Market Media
Medical Membership Metals Mill Mission Mobility Motors Museum Music Network Newspapers Nursery Observers Orchard
Orchestra Organization Outfitters Outreach Packaging Park Partnership Pharmacy Pictures Plant Plastics Play Post Press
Print Printers Professionals Program Project Properties Publishers Publishing Quarterly Radio Railway Realty Records
Rentals Research Resources Ring Robotics School Security Settlement Shipping Shop Silk Software Solutions Sport
Staffing Station Store Studio Supplies Supply Support Surveyors Syndicate System Systems Tank Team Technologies
Technology Telecom Textiles Theatre Tools Transit Transport Travel University Ventures Watch Wealth Wing Workshop Yard
"""

REGIONS = """
Alpine Arctic Associated Atlantic Austral Boreal Central Coastal Combined Crown Desert Dry East Eastern Equatorial Far
Federated Free Grand Great Greater Green Harbor High Highland Hill Independent Inland Inner Island Joint Lake Lakeland
Lesser Little Long Low Lower Lowland Maritime Middle Midland Moorland Mountain New Nine North Northern Northwest
Oceanic Old Outer Outland Pastoral Peninsular Plains Polar Prairie Red River Riverine Rocky Royal Savanna Seven Silver
Six South Southeast Southern Sovereign Sunlit Ten Three Trans Tri Tropical Twelve Twin Two Ultra Unified Uniform
Upland Uplands Upper Valley Vast Verdant West Western White Wild Windward Woodland Young
"""

# GIVEN mixes the first names of women and of men. The two lists of first_names.py hold one kind each.
LISTS = {"given": GIVEN, "noun": NOUNS, "region": REGIONS, "women": first_names.WOMEN, "men": first_names.MEN}

ONSETS = ("b bl br c ch cr d dr f fl fr g gl gr h j k kl kr l m n p pl pr qu r s sk sl st str sv t th tr v w y z "
          "ab ad al am an ar as av eb ed el em en er es ev ib id il im in ir is iv ob od ol om on or os ov ub ud ul um "
          "un ur us uv")
VOWELS = "a e i o u"
CODAS = "l m n r s v ld lm nd rk rn"
# For a word longer than one beginning and one ending. With a few of them only, long names came out as near copies.
LINKS = "a el in or um ad ov is ane ilo oma uri eda avo ino usa eri ona ema ula eral inder amor ovan aste ulin iran"
ENDINGS = {
    "forename": "a ia ina ela ora ea an en on in el iel ael eth is us as o io eo e ie ene ette ine ian ius ion mir win "
                "ric ard bert mund sten var dan wen lyn nah or er ar i y ys ix ias ian ion eon iam uel oel ito ino ado "
                "aldo ando elio erio ulia ilia onia aida eida ira ola ula ama ima eva ova ice uce oise elle",          # when no given name fits
    "surname": "a ova ella ara ovska omb ob ic ac anic ard gard mond feld stead e dale more combe ette ave off hoff "
               "dorf eff ing berg burg ling ung ich ath ough eth worth i etti elli ani ovi ek ik beck mark wick brook "
               "el ell dell wall am ham holm strom heim en on ton den sen man o ano etto ino op thorp rup er or mar "
               "ner acher is as es ers ings akis et ott hurst holt hart croft u escu ov ev enkov ow low shaw row ix ax "
               "aux y ey ley by ney ovsky ez itz owicz utz eno ono uno alo elo ilo olo amo emo imo omo ion ian ean oan "
               "eon ien ain oun iel uel ial eal ein aun uin iun oin iam eam aim eim oum ium uam ael oel eil ail oil oul eul oro iro ero ato ito oto edo ido ada ida oda ana ena ina ona ima oma",
    "brand": "a ora ara ova ia ica ib ab ic ec omac ed ad ond oid e ore ique ance ive if eff ag ing ung esh ath ith i "
             "oni ati ak ek ik eck al el il ell om um em ium on en ex ix ax ox o ino ero eo op ip up er or ar ur is os "
             "us as ys et it ent ast u eau iv ev ow ew y ity ely ory iz oz az",
    "country": "ia a ova onia ara andia ab ob oc ac anoc land gard ad ond e ique ore ene af eg borg ag esh ath i ati "
               "uri ak ik ok al el il om um am istan en on in o ago ino op ap ar mar or ur ador is os as us et ut ost "
               "u aru av ov ow aw ax ix ay any ovy iz oz",
    "origin": "ian ish ic ine ese an al ar ite",
}
# Endings with one vowel, such as -ark and -ert: without them a name with few vowels finds too few that differ.
CLUSTERS = "ck nk rk lk sk rn ln nn hn rl ll rm lm mm rp lp mp rd ld nd rs ns ls ss rt lt nt st sh th ch ng rg ft x z w p t"
for _kind in ("surname", "forename", "brand"):
    ENDINGS[_kind] = " ".join(dict.fromkeys((*ENDINGS[_kind].split(), *(
        vowel + cluster for cluster in CLUSTERS.split() for vowel in VOWELS.split()))))
# What the parts give by accident: real countries, companies and people, ordinary words (a placebo called Zone would be
# found in the text that an agent program puts around every task), and words nobody should read in a name.
NEVER = frozenset("""aldi asus benin bin binance brin bundy canon chanel chavez cheney chile china chirac denmark dirac
                  dominica dove finland goldman hinton holland honda india indian iran jamaica karelia klarna lenin lula mali
                  merkel moldova oman palau palin panama pele peru presley puma rolex romney samoa sanders sisi sony stalin
                  thunberg turing turkey visa wales yemen zara""".split())
ORDINARY = frozenset("""
above alive allow almost alone ani animal any ara are arena arrow aru ave avoid balance band banner bar bare barley
barn base based bases basic below bind binder binding bold bone bonus bor born borrow bos bus busy calling calm came
can candor car care case cases char chorus chose chosen civic col cold colon color come comes coming core corner cover
covers crane cur dale dark deny derive dev dim dinner dis don done donor drive driven driver drives driving drum
during element eleven enamel end ended ending endings enough eral erase even evening evenings event ever every fan far
fare file files filing filling film final find finder finding fine finish finite fire fired firing five flan fold
folded folder folders folding follow fond fork frame framed frames from fun fund game games garden gave give given
gives giving gloves gold gone grammar granite ham hand handed handling hare has have hem her here heron him hire hired
his hold holding hole holm home homes honey horn hum human indent index inner instead island jam jane jar jury kernel
kin kind land landed landing lane lemon lend lender lenders level limit linen lines lino live lived lively lives lone
lora lose loses losing love lovely man many mar mark marked marker markers market marking markup marrow memory menu
menus mere merely mild milder mile miles min mind minding mine minus moment money more morning move moves moving mural
music name names naming nan narrow never nine non none nor novel old older omit one ones ora ore ory ova oven over
pale paler panel par param parent parish parity park parking pending per pile pin plan planet planner plum plural plus
polite pond pos present prevent pros prose prove proves pure purely quality query ram ran random rare rarely raven
relay rely render renders reset rev rise rises rival river role roles rolling rose rule rules ruling run runner sale
same save saved saves saving sen send sender sending serif seven silent slim sliver sold sole solely solo some stale
star stem stereo stolen stone stones store stores story stove strom sum sun sure surely tan tar telling ten tend than
them theme then there these this thorough those thus tiles tiling time timed timer times timing tin tiny told ton torn
tram travel trim truly tune tuned tuner tuners tuning turn turned turning turnip under uneven unique unit unused urn
use used user users uses valley very visit warn warning warnings was wave waves were willow win wind winding window
wire wiring won wonder wonders work worked worker workers working yellow yes zero zone
""".split())
RUDE = ("anal anus arse bitch boob cock coon crap cum cunt damn dick dyke fag fart fuc fuk gay homo jap kike lesb nazi "
        "negr nig paki pee penis perv pis poo porn prick pus queer rape rapi retar scum semen sex shi slag slav slut "
        "sodom spic suck tard terr tit tran turd twat vagin vulv wank whor").split()

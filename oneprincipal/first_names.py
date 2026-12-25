"""Real first names of women and of men, for the placebos of a person (names.py). Data only.

The program never guesses whether a principal bears a woman's or a man's name: whoever starts a run says it with --first-names. The names are the men's and the 1,000 most
common women's of the first names of the USA, as far as at least 95 of 100 bearers are of that kind by the census of 1990, and without those that a reading by eye took out.
In the repository of this engine, oneprincipal/first_names_left_out.tsv names every one that was left out, with its reason. The names come from one country, so they say nothing about where a principal comes from.
"""

WOMEN = """
Abbie Abby Abigail Ada Addie Adela Adelaide Adele Adeline Adriana Adrianne Adrienne Agnes Aida Aileen Aimee
Aisha Alana Alba Alberta Alejandra Alexandra Alfreda Alice Alicia Aline Alisa Alisha Alison Alissa Allene
Allie Allison Allyson Alma Alta Althea Alyce Alyson Alyssa Amalia Amanda Amber Amelia Amie Amparo Amy Ana
Anastasia Andrea Angela Angelia Angelica Angelina Angeline Angelique Angelita Angie Anita Ann Anna Annabelle
Anne Annette Annie Annmarie Antoinette April Araceli Arlene Arline Ashlee Ashleigh Ashley Audra Audrey Augusta
Aurelia Aurora Autumn Ava Avis Barbara Beatrice Beatriz Becky Belinda Belle Benita Bernadette Bernadine
Bernice Berta Bertha Beryl Bessie Beth Bethany Betsy Bette Bettie Betty Bettye Beulah Beverley Beverly Bianca
Blanca Blanche Bobbi Bonita Bonnie Brandi Brandie Brenda Briana Brianna Bridget Bridgett Bridgette Brigitte
Brittany Brittney Brooke Caitlin Callie Camilla Camille Candace Candice Cara Carissa Carla Carlene Carmela
Carmella Carol Carole Caroline Carolyn Carrie Caryn Casandra Cassandra Catalina Catherine Cathleen Cathryn
Cathy Cecelia Cecile Cecilia Celeste Celia Celina Chandra Charity Charlene Charlotte Charmaine Chelsey Cheri
Cherie Cheryl Christa Christi Christie Christina Christine Christy Chrystal Cindy Claire Clara Clare Clarice
Clarissa Coleen Colette Colleen Concepcion Concetta Connie Constance Consuelo Cora Corina Corine Corinne
Cornelia Corrine Cortney Cristina Crystal Cynthia Daisy Daphne Darcy Darla Darlene Dawn Dayna Deana Deann
Deanna Deanne Debbie Debora Deborah Debra Deena Deidra Deidre Deirdre Delia Della Delma Delores Deloris
Demetria Dena Denice Denise Desiree Dessie Diana Diane Diann Dianna Dianne Dina Dionne Dollie Dolores Dona
Donna Dora Doreen Doretha Doris Dorothea Dorothy Dottie Earlene Earline Earnestine Ebony Edith Edna Edwina
Edythe Effie Eileen Elaine Elba Elda Eleanor Elena Elida Elinor Elisa Elisabeth Elise Eliza Elizabeth Ella
Ellen Elma Elnora Eloise Elsa Elsie Elva Elvia Emilia Emilie Emily Emma Enid Erica Ericka Erika Erin Erma Erna
Ernestina Ernestine Esmeralda Esperanza Essie Estela Estella Estelle Ester Esther Ethel Etta Eugenia Eula
Eunice Eva Evangelina Evangeline Evelyn Faith Fay Faye Felecia Felicia Fern Flora Florence Florine Flossie
Fran Francine Francisca Freda Freida Frieda Gabriela Gabrielle Gail Gayla Gena Genevieve Georgette Georgina
Geraldine Geri Germaine Gertrude Gilda Gina Gladys Glenda Glenna Gloria Goldie Grace Gracie Graciela Greta
Gretchen Griselda Gussie Gwen Gwendolyn Haley Hallie Harriet Harriett Hattie Hazel Heather Heidi Helen Helena
Helene Helga Henrietta Herminia Hilary Hilda Hollie Holly Ida Ila Ilene Imelda Imogene Ina Ines Inez Iola
Irene Iris Irma Isabel Isabella Isabelle Iva Ivy Jacklyn Jaclyn Jacqueline Jacquelyn Jacquline Jade Jami Jana
Jane Janell Janelle Janet Janette Janice Janie Janine Janis Janna Jannie Jaqueline Jasmin Jayne Jeanette
Jeanie Jeanine Jeanne Jeannette Jeannie Jeannine Jenifer Jenna Jennie Jennifer Jenny Jeri Jerri Jessica Jill
Jillian Joan Joann Joanna Joanne Jocelyn Jodi Jodie Johanna Jolene Joni Josefa Josefina Josephine Josie Joy
Joyce Juana Juanita Judi Judith Judy Julia Juliana Julianne Julie Juliette Justina Justine Kaitlin Kaitlyn
Kara Kari Karin Karla Karyn Kate Katelyn Katharine Katherine Katheryn Kathi Kathie Kathleen Kathrine Kathryn
Kathy Katie Katina Katrina Katy Kay Kaye Kayla Keisha Kelli Kellie Kelsey Kendra Keri Kerri Kimberlee
Kimberley Kimberly Kirsten Krista Kristen Kristi Kristie Kristin Kristina Kristine Kristy Krystal Krystle
Lacey Ladonna Lakeisha Lakesha Lakisha Lana Lashonda Latanya Latasha Latisha Latonya Latoya Laura Laurel
Lauren Lauri Laurie Lavonne Lawanda Lea Leah Leann Leanna Leanne Leeann Leila Lela Lelia Lena Lenora Lenore
Leola Leona Leonor Lesa Lessie Leta Letha Leticia Letitia Libby Lidia Lila Lilia Lilian Liliana Lillian Lillie
Lilly Lily Lina Linda Lisa Liz Liza Lizzie Lois Lola Lora Loraine Lorena Lorene Loretta Lori Lorie Lorna
Lorraine Lorrie Lottie Louella Louisa Louise Luann Lucia Lucile Lucille Lucinda Lucy Luella Luisa Lula Luz
Lydia Lynda Lynette Lynne Lynnette Mabel Mable Madeleine Madeline Madelyn Madge Mae Magdalena Mai Malinda
Mallory Mamie Mandy Manuela Mara Marcella Marci Marcia Marcie Marcy Margaret Margarita Margery Margie Margo
Margot Margret Mari Maria Marian Mariana Marianne Maribel Maricela Marie Marietta Marilyn Marisa Marisol
Marissa Maritza Marjorie Marla Marlene Marquita Marsha Marta Martha Martina Marva Mary Maryann Maryanne
Marybeth Maryellen Marylou Matilda Mattie Maude Maura Maureen Mavis Maxine Mayra Meagan Megan Meghan Melanie
Melba Melinda Melisa Melissa Melody Melva Meredith Mia Michaela Michele Michelle Milagros Mildred Millicent
Millie Mina Mindy Minerva Miranda Miriam Misty Mitzi Mollie Molly Mona Monica Monika Monique Muriel Myra Myrna
Myrtle Nadia Nadine Nancy Nanette Nannie Naomi Natalia Natalie Nelda Nell Nellie Nelly Nettie Neva Nichole
Nicole Nikki Nina Nita Noelle Noemi Nola Nona Nora Noreen Norma Octavia Ofelia Ola Olga Olive Olivia Opal Ora
Paige Pam Pamela Pansy Patrice Patricia Patsy Patti Patty Paula Paulette Pauline Pearl Pearlie Peggy Penelope
Penny Petra Phyllis Polly Priscilla Rachael Rachel Rachelle Rae Ramona Randi Raquel Rebeca Rebecca Rebekah
Regina Rena Renae Renee Reva Reyna Rhea Rhoda Rhonda Rita Roberta Robyn Rochelle Rocio Ronda Rosa Rosalia
Rosalie Rosalyn Rosanna Rosanne Rose Roseann Rosella Rosemarie Rosemary Rosetta Rosie Roslyn Rowena Roxanne
Roxie Ruby Ruth Ruthie Sabrina Sadie Sallie Sally Sandra Sara Sarah Saundra Selena Selina Selma Serena Shana
Shanna Shari Sharlene Sharon Sharron Shauna Shawna Sheena Sheila Shelia Shelley Shelly Sheree Sheri Sherri
Sherrie Sherry Sheryl Shirley Silvia Simone Socorro Sofia Sondra Sonia Sonja Sonya Sophia Staci Stacie
Stefanie Stella Stephanie Sue Susan Susana Susanna Susanne Susie Suzanne Suzette Sybil Sylvia Tabatha Tabitha
Tamara Tameka Tamera Tami Tamika Tammi Tammie Tammy Tamra Tania Tanisha Tanya Tara Tasha Teresa Teri Terra
Terri Terrie Tessa Thelma Theresa Therese Tia Tiffany Tina Tisha Toni Tonia Tonya Tori Traci Tracie Tricia
Trina Trisha Trudy Twila Ursula Valarie Valeria Valerie Vanessa Velma Vera Verna Veronica Vicki Vickie Vicky
Victoria Vilma Viola Violet Virgie Virginia Vivian Vonda Wanda Wendi Wendy Wilda Willa Wilma Winifred Yesenia
Yolanda Yvette Yvonne Zelma
"""

MEN = """
Aaron Abdul Abe Abel Abraham Abram Adalberto Adam Adan Agustin Ahmad Ahmed Alan Albert Alberto Alden Aldo Alec
Alejandro Alex Alfonso Alfonzo Alfred Alfredo Allan Alonso Alonzo Alphonse Alphonso Alton Alvaro Alvin Amado
Ambrose Amos Andre Andreas Andres Andrew Andy Angelo Anibal Anthony Antoine Anton Antone Antonio Antony Antwan
Archie Arden Arlen Arlie Armand Armando Arnoldo Arnulfo Aron Arron Arthur Arturo Aurelio Barry Bart Basil Beau
Ben Benedict Benjamin Benny Bernard Bernardo Bert Bertram Bill Billy Blaine Blake Bob Bobby Boris Brad
Bradford Bradley Branden Brandon Brant Brendan Brendon Brent Brenton Bret Brett Brian Brice Broderick Bruce
Bruno Bryan Bryce Bryon Bud Buford Burl Burt Byron Caleb Calvin Carl Carlo Carlos Carlton Carmelo Carmine
Cedric Cedrick Cesar Chad Chadwick Charles Charley Chauncey Chet Christopher Chuck Clarence Clay Clayton
Clement Clemente Cletus Cliff Clifford Clifton Clint Clyde Cody Colin Collin Colton Conrad Cordell Corey
Cornelius Cornell Coy Craig Cristobal Curt Curtis Cyril Cyrus Damian Damien Damion Damon Dane Dante Darell
Daren Darin Dario Darius Daron Darrel Darrell Darren Darrick Darrin Darron Darryl Daryl Dave David Deandre
Deangelo Delbert Delmar Delmer Demarcus Denis Dennis Derek Derick Derrick Deshawn Desmond Dewayne Dewey Dewitt
Diego Dino Dirk Domenic Domingo Dominic Dominick Donn Donnell Donny Donovan Donte Doug Douglas Douglass Drew
Duane Dudley Dustin Dwain Dwayne Dwight Dylan Earle Earnest Eddy Edgar Edgardo Edmond Edmund Edmundo Eduardo
Edward Edwardo Edwin Efrain Efren Elbert Elden Eldon Eli Elias Elijah Eliseo Elliot Ellsworth Elmer Eloy Elroy
Elton Elvin Elwood Emanuel Emerson Emery Emil Emile Emilio Emmanuel Emmett Emmitt Emory Enoch Enrique Erasmo
Eric Erich Erick Erik Ernest Ernesto Ernie Errol Ervin Erwin Esteban Ethan Eugene Eugenio Eusebio Evan Everett
Everette Ezekiel Ezequiel Ezra Fabian Faustino Fausto Federico Felipe Felix Felton Ferdinand Fermin Fernando
Filiberto Florencio Florentino Floyd Forrest Francisco Frank Franklyn Fred Frederic Frederick Fredric Fredrick
Fritz Gabriel Galen Garland Garret Garry Garth Gary Gaston Gavin Genaro Geoffrey George Gerald Geraldo Gerard
Gerardo Gil Gilbert Gilberto Gino Giovanni Giuseppe Glen Glenn Gonzalo Grady Graig Granville Greg Gregg
Gregorio Gregory Guillermo Gus Gustavo Hank Hans Harlan Harland Harold Harry Harvey Hassan Haywood Heath
Hector Henry Herb Herbert Heriberto Herman Herschel Hershel Hilario Hilton Hipolito Hiram Hobert Horace
Horacio Hosea Hoyt Hubert Huey Hugh Hugo Humberto Hyman Ian Ignacio Irvin Irving Irwin Isaac Isaiah Isaias
Isiah Isidro Ismael Ivan Jacinto Jack Jacob Jacques Jake Jamaal Jamal Jamar Jamel James Jamison Jared Jarod
Jarred Jarrett Jarrod Jarvis Jason Javier Jay Jayson Jed Jeff Jeffery Jeffrey Jeffry Jerald Jeramy Jere
Jeremiah Jeremy Jermaine Jerold Jerome Jeromy Jerrell Jerrod Jerrold Jerry Jess Jesse Jim Jimmy Joaquin Joe
Joel John Johnathan Johnathon Johnny Jon Jonah Jonas Jonathan Jonathon Jordon Jorge Jose Josef Joseph Josh
Joshua Josiah Josue Juan Judson Jules Julian Julio Julius Justin Kareem Karl Keenan Keith Kelvin Ken Kendrick
Kenneth Kenny Kent Kenton Keven Kevin Kip Kirk Korey Kory Kraig Kristofer Kristopher Kurt Kurtis Kyle Lamar
Lamont Lance Landon Lanny Larry Laurence Lawrence Lazaro Leandro Leif Leland Lemuel Lenard Lenny Leo Leon
Leonard Leonardo Leonel Leroy Les Lester Levi Lino Linwood Lionel Lloyd Lon Lonny Lorenzo Louis Lowell Loyd
Luciano Lucien Lucio Lucius Luigi Luis Luke Luther Lyle Lyman Lynwood Mac Malcolm Malik Manuel Marc Marcel
Marcelino Marcellus Marcelo Marco Marcos Marcus Margarito Mariano Mario Mark Markus Marlon Marvin Mathew Matt
Matthew Maurice Mauricio Mauro Max Maximo Mel Melvin Mervin Michael Miguel Mike Mikel Milford Millard Milo
Milton Miquel Mitch Mitchel Modesto Moises Monte Monty Mose Moshe Myles Myron Nathan Nathanael Nathaniel Ned
Neil Nestor Neville Nicholas Nick Nickolas Nicolas Nigel Noah Noe Nolan Norbert Norberto Norman Normand
Octavio Odis Olen Olin Omar Omer Oren Orlando Orval Orville Oscar Osvaldo Oswaldo Otis Otto Owen Pablo
Pasquale Patrick Paul Pedro Percy Pete Peter Phil Philip Phillip Pierre Porfirio Preston Quentin Quincy
Quintin Quinton Ralph Ramiro Ramon Randal Randall Randell Randolph Randy Rashad Raul Ray Rayford Raymon
Raymond Raymundo Reggie Reginald Reinaldo Renaldo Renato Reuben Rex Reynaldo Rhett Ricardo Richard Richie Rick
Rickey Ricky Rico Rigoberto Rob Robby Robert Roberto Rocco Rod Roderick Rodger Rodney Rodolfo Rodrick Rodrigo
Rogelio Roger Roland Rolando Rolf Rolland Roman Ron Ronald Ronnie Ronny Roscoe Rosendo Roy Ruben Rubin Rueben
Rufus Rupert Russ Russel Russell Rusty Ryan Sal Salvador Salvatore Sam Sammy Samuel Sanford Saul Scot Scott
Sean Sebastian Sergio Seth Seymour Shad Shane Shaun Sheldon Sherman Sherwood Shon Silas Simon Solomon Stan
Stanley Stefan Stephan Stephen Sterling Steve Steven Stuart Sylvester Tad Ted Teddy Teodoro Terence Terrance
Terrell Terrence Thad Thaddeus Theodore Theron Thurman Tim Timmy Timothy Titus Tobias Tod Todd Tom Tommy Toney
Tony Travis Trent Trenton Trevor Trey Troy Tuan Tyler Tyree Tyrell Tyron Tyrone Vance Vern Vernon Vicente
Victor Vince Vincent Vincenzo Virgil Virgilio Vito Wally Walter Waylon Wayne Weldon Wendell Werner Wesley
Weston Wilber Wilbert Wilbur Wilburn Wilford Wilfred Wilfredo Willard William Willy Wilmer Wilton Winford
Winfred Zachariah Zachary Zachery Zack Zane
"""

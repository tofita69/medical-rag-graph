import os
import re
from dotenv import load_dotenv
from neo4j import GraphDatabase
from llama_index.llms.openai_like import OpenAILike

load_dotenv()

class MedicalGraphBot:
    def __init__(self):
        self.uri = os.getenv("NEO4J_URI")
        self.user = os.getenv("NEO4J_USERNAME")
        self.password = os.getenv("NEO4J_PASSWORD")
        # On garde le driver générique ici
        self.driver = GraphDatabase.driver(self.uri, auth=(self.user, self.password))
        
        self.llm = OpenAILike(
            model="deepseek-chat",
            api_base="https://api.deepseek.com",
            api_key=os.getenv("DEEPSEEK_API_KEY"),
            is_chat_model=True,
            temperature=0.0
        )
        
        self.schema_hint = """
        Nœuds : (:Patient {name, age, sex}), (:Symptom {name}), (:Condition {name})
        Relations : (:Patient)-[:PRESENTS_WITH]->(:Symptom), (:Patient)-[:HAS_CONDITION]->(:Condition)
        """

    def extract_cypher(self, text):
        match = re.search(r'```(?:cypher)?(.*?)```', text, re.DOTALL)
        if match: return match.group(1).strip()
        if "MATCH" in text: return text[text.find("MATCH"):].strip()
        return text.strip()

    def get_cypher_query(self, question):
        # Prompt amélioré pour utiliser OPTIONAL MATCH (évite de renvoyer vide si pas de symptôme)
        prompt = f"""
        Tu es un expert Neo4j. Génère une requête Cypher pour la base 'clinical'.
        
        RÈGLES IMPORTANTES :
        1. Utilise `OPTIONAL MATCH` pour les relations, car un patient n'a pas toujours tout.
        2. Recherche insensible à la casse : `WHERE toLower(p.name) CONTAINS toLower("partie_du_nom")`.
        3. Retourne toujours les propriétés du patient (age, sex).

        Exemple de structure attendue :
        MATCH (p:Patient)
        WHERE toLower(p.name) CONTAINS toLower("...")
        OPTIONAL MATCH (p)-[:PRESENTS_WITH]->(s:Symptom)
        OPTIONAL MATCH (p)-[:HAS_CONDITION]->(c:Condition)
        RETURN p, collect(distinct s.name) as symptoms, collect(distinct c.name) as conditions

        Question : "{question}"
        """
        response = self.llm.complete(prompt)
        return self.extract_cypher(str(response))

    def run_query(self, query):
        # --- C'EST ICI QUE C'ÉTAIT CASSÉ ---
        # On force la connexion à la base "clinical" où sont vos données
        with self.driver.session(database="clinical") as session:
            try:
                if any(x in query.upper() for x in ["DELETE", "DETACH", "CREATE", "SET"]):
                    return "Action interdite."
                result = session.run(query)
                return [record.data() for record in result]
            except Exception as e:
                print(f"❌ Erreur Cypher : {e}")
                return []

    def generate_response(self, question, context):
        if not context: return "Désolé, aucune info trouvée pour ce patient dans la base 'clinical'."
        prompt = f"""
        Agis comme un docteur. Résume l'état du patient basé sur ces données JSON.
        
        Données : {context}
        Question : "{question}"
        
        Réponse (courte, avec émojis médicaux) :
        """
        return str(self.llm.complete(prompt))

    def ask(self, question):
        cypher = self.get_cypher_query(question)
        print(f"💻 Cypher: {cypher}")
        results = self.run_query(cypher)
        return self.generate_response(question, results)
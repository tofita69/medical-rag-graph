from flask import Flask, jsonify, request
from flask_cors import CORS
from neo4j import GraphDatabase
import os
import sys
from dotenv import load_dotenv
from Ingestor import MedicalGraphIngestor

load_dotenv()
app = Flask(__name__)
CORS(app) 

DB_NAME = "clinical"
driver = GraphDatabase.driver(os.getenv("NEO4J_URI"), auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")))

# Chargement Chatbot
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from retriever import MedicalGraphBot
chatbot = MedicalGraphBot()

@app.route('/api/patients', methods=['GET'])
def get_patients():
    with driver.session(database=DB_NAME) as session:
        result = session.run("MATCH (p:Patient) RETURN p.name AS name ORDER BY p.name")
        return jsonify([record["name"] for record in result])
    
# --- AJOUTE CES ROUTES DANS APP.PY ---

@app.route('/api/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({"error": "Aucun fichier reçu"}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "Nom de fichier vide"}), 400

    if file and file.filename.endswith('.pdf'):
        # 1. Sauvegarde temporaire du PDF
        upload_folder = os.path.join(os.getcwd(), 'temp_uploads')
        os.makedirs(upload_folder, exist_ok=True)
        file_path = os.path.join(upload_folder, file.filename)
        file.save(file_path)

        try:
            print(f"🚀 Reçu : {file.filename}")
            
            # 2. APPEL DU SCRIPT DE LIASON
            ingestor = MedicalGraphIngestor()
            ingestor.process_pdf(file_path) # <--- C'est ici que la magie opère
            
            return jsonify({"message": f"Succès ! {file.filename} a été analysé et ajouté au graphe."}), 200
            
        except Exception as e:
            # En cas d'erreur, on l'affiche dans le terminal pour débugger
            import traceback
            traceback.print_exc()
            return jsonify({"error": str(e)}), 500
        finally:
            # 3. Nettoyage
            if os.path.exists(file_path):
                os.remove(file_path)

    return jsonify({"error": "Format invalide (PDF requis)"}), 400

@app.route('/api/graph/<patient_name>', methods=['GET'])
def get_graph(patient_name):
    print(f"🔍 Graph pour : {patient_name}")
    nodes = []
    links = []
    node_ids = set()

    with driver.session(database=DB_NAME) as session:
        # NOUVELLE REQUÊTE : Récupère Patient + Symptômes/Conditions + Voisins
        query = """
        MATCH (p:Patient {name: $name})
        OPTIONAL MATCH (p)-[r1]-(n1)
        OPTIONAL MATCH (n1)-[r2]-(n2:Patient)
        WHERE n2 IS NOT NULL AND elementId(n2) <> elementId(p)
        RETURN p, r1, n1, labels(n1) as n1_labels, r2, n2
        LIMIT 100
        """
        results = session.run(query, name=patient_name)
        
        # 1. Nœud Patient Central (avec Age/Sexe)
        # On doit le créer même si pas de résultats (patient isolé)
        if patient_name not in node_ids:
            # On fait une petite requête pour choper les props si results est vide
            p_props = session.run("MATCH (p:Patient {name: $name}) RETURN p.age as age, p.sex as sex", name=patient_name).single()
            age = p_props["age"] if p_props else "?"
            sex = p_props["sex"] if p_props else "?"
            
            nodes.append({
                "id": patient_name, 
                "name": patient_name, 
                "group": "Patient", 
                "val": 30,
                "age": age, # Info envoyée au front
                "sex": sex
            })
            node_ids.add(patient_name)

        for record in results:
            if not record["n1"]: continue # Si patient isolé

            # --- NIVEAU 1 : Symptômes / Maladies ---
            n1 = record["n1"]
            n1_id = f"node_{n1.element_id}" if hasattr(n1, 'element_id') else f"node_{n1.id}"
            labels = record["n1_labels"]
            
            group = "Other"
            if "Condition" in labels: group = "Condition" # Rouge
            elif "Symptom" in labels: group = "VitalSign" # Orange (On recycle la couleur VitalSign)
            
            if n1_id not in node_ids:
                nodes.append({"id": n1_id, "name": n1["name"], "group": group, "val": 15})
                node_ids.add(n1_id)
            
            # Lien Patient -> n1
            link_key = f"{patient_name}-{n1_id}"
            links.append({"source": patient_name, "target": n1_id, "label": type(record["r1"]).__name__})

            # --- NIVEAU 2 : Voisins ---
            n2 = record["n2"]
            if n2:
                n2_name = n2["name"]
                if n2_name not in node_ids:
                    nodes.append({
                        "id": n2_name, 
                        "name": n2_name, 
                        "group": "Patient", 
                        "val": 10,
                        "age": n2.get("age", "?"),
                        "sex": n2.get("sex", "?")
                    })
                    node_ids.add(n2_name)
                
                # Lien n1 -> Voisin
                links.append({"source": n1_id, "target": n2_name, "label": "Partagé", "color": "#64748b"})

    # Déduplication des liens
    unique_links = []
    seen_links = set()
    for l in links:
        # On crée une clé unique pour chaque lien pour éviter les doublons qui saturent le moteur
        link_key = f"{l['source']}-{l['target']}"
        if link_key not in seen_links:
            unique_links.append(l)
            seen_links.add(link_key)
            
    return jsonify({"nodes": nodes, "links": unique_links})

@app.route('/api/chat', methods=['POST'])
def chat():
    return jsonify({"response": chatbot.ask(request.json.get('message'))})

@app.route('/api/stats', methods=['GET'])
def get_stats():
    # Stats adaptées au nouveau schéma
    with driver.session(database=DB_NAME) as session:
        conds = session.run("MATCH (c:Condition) RETURN c.name as name, count(*) as count ORDER BY count DESC LIMIT 5")
        symps = session.run("MATCH (s:Symptom) RETURN s.name as name, count(*) as count ORDER BY count DESC LIMIT 5")
        return jsonify({
            "conditions": [{"name": r["name"], "count": r["count"]} for r in conds],
            "drugs": [{"name": r["name"], "count": r["count"]} for r in symps] # On met les symptômes dans la boite "drugs" pour l'affichage
        })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
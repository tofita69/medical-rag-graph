import os
import random
import uuid
from dotenv import load_dotenv
from neo4j import GraphDatabase
from datetime import datetime, timedelta

load_dotenv()

class MedicalDataSimulator:
    def __init__(self):
        print("🏭 Initialisation de l'Usine à Patients (Bulk Generator)...")
        uri = os.getenv("NEO4J_URI")
        user = os.getenv("NEO4J_USERNAME")
        password = os.getenv("NEO4J_PASSWORD")
        self.db_name = "clinical"
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

        # --- NOTRE ONTOLOGIE (Les Bacs Partagés) ---
        self.conditions = ["Hypertension", "Diabète Type 2", "Glioblastome", "Céphalées", "Asthme", "Gastrite"]
        self.drugs = ["Paracétamol", "Metformine", "Ibuprofène", "Amoxicilline", "Ventoline"]
        self.vitals = ["Tension Artérielle", "Poids", "Fréquence Cardiaque", "SpO2", "Température"]
        self.body_parts = ["Lobe Frontal", "Poumon Gauche", "Estomac", "Cœur"]
        
        # Prénoms/Noms pour faire réaliste
        self.first_names = ["Yassine", "Sarah", "Mohamed", "Julie", "John", "Fatima", "Pierre", "Sophie", "Lucas", "Emma"]
        self.last_names = ["Jaadan", "Doe", "Smith", "Dubois", "Martin", "Bernard", "Petit", "Moreau", "Leroy"]

    def generate_random_patient(self):
        """Génère un profil médical cohérent au format JSON"""
        first = random.choice(self.first_names)
        last = random.choice(self.last_names)
        name = f"{first} {last} {random.randint(1, 999)}" # Ajout d'un ID pour éviter les doublons noms
        
        profile = {
            "patient": {
                "name": name,
                "age": random.randint(18, 90),
                "gender": random.choice(["M", "F"])
            },
            "vitals": [],
            "conditions": [],
            "medications": [],
            "images": [],
            "family_history": []
        }

        # 1. Générer des Vitals (2 à 4 par patient)
        for _ in range(random.randint(2, 4)):
            concept = random.choice(self.vitals)
            val = "N/A"
            if concept == "Tension Artérielle": val = f"{random.randint(110,160)}/{random.randint(70,100)}"
            elif concept == "Poids": val = f"{random.randint(50,110)}kg"
            elif concept == "Fréquence Cardiaque": val = f"{random.randint(60,100)} bpm"
            elif concept == "SpO2": val = f"{random.randint(94,100)}%"
            
            profile["vitals"].append({"concept": concept, "value": val})

        # 2. Générer des Conditions & Médicaments liés
        # (On essaie de garder une petite cohérence : Si Diabète -> Metformine)
        nb_cond = random.randint(1, 3)
        for _ in range(nb_cond):
            cond = random.choice(self.conditions)
            profile["conditions"].append({"concept": cond, "status": "Active"})
            
            # Logique simple de prescription
            if cond == "Diabète Type 2":
                profile["medications"].append({"concept": "Metformine", "dosage": "500mg"})
            elif cond == "Céphalées" or cond == "Glioblastome":
                profile["medications"].append({"concept": "Paracétamol", "dosage": "1000mg"})
            elif cond == "Asthme":
                profile["medications"].append({"concept": "Ventoline", "dosage": "2 puffs"})

        # 3. Générer une Image (1 chance sur 3)
        if random.random() < 0.33:
            linked_condition = profile["conditions"][0]["concept"] if profile["conditions"] else "Check-up"
            profile["images"].append({
                "id": f"IMG-{uuid.uuid4().hex[:8].upper()}",
                "modality": random.choice(["IRM", "Scanner", "Radio"]),
                "linked_condition": linked_condition
            })

        # 4. Générer Lien Génétique (1 chance sur 5)
        if random.random() < 0.2:
            relation = random.choice(["Father", "Mother", "Grandfather"])
            disease = random.choice(self.conditions)
            profile["family_history"].append({"relation": relation, "condition_concept": disease})

        return profile

    def bulk_insert(self, num_patients=50):
        print(f"🚀 Démarrage de l'injection de {num_patients} patients...")
        
        with self.driver.session(database=self.db_name) as session:
            for i in range(num_patients):
                data = self.generate_random_patient()
                
                # --- CYPHER IDENTIQUE AU SCRIPT PRÉCÉDENT ---
                # A. Créer le Patient
                session.run("""
                    MERGE (p:Patient {name: $name})
                    SET p.age = $age, p.gender = $gender
                """, name=data['patient']['name'], age=data['patient']['age'], gender=data['patient']['gender'])

                # B. Lier aux Vitals (Ontologie)
                for v in data['vitals']:
                    session.run("""
                        MATCH (p:Patient {name: $p_name})
                        MERGE (c:VitalSign {name: $concept})
                        MERGE (p)-[r:HAS_VITAL]->(c)
                        SET r.value = $val
                    """, p_name=data['patient']['name'], concept=v['concept'], val=v['value'])

                # C. Lier aux Conditions (Ontologie)
                for c in data['conditions']:
                    session.run("""
                        MATCH (p:Patient {name: $p_name})
                        MERGE (cond:Condition {name: $concept})
                        MERGE (p)-[r:HAS_CONDITION]->(cond)
                        SET r.status = $status
                    """, p_name=data['patient']['name'], concept=c['concept'], status=c['status'])

                # D. Lier aux Médicaments (Ontologie)
                for d in data['medications']:
                    session.run("""
                        MATCH (p:Patient {name: $p_name})
                        MERGE (drug:Drug {name: $concept})
                        MERGE (p)-[r:TAKES]->(drug)
                        SET r.dosage = $dosage
                    """, p_name=data['patient']['name'], concept=d['concept'], dosage=d['dosage'])

                # E. Créer les Images (Nouveaux nœuds uniques)
                for img in data['images']:
                    session.run("""
                        MATCH (p:Patient {name: $p_name})
                        MERGE (i:MedicalImage {id: $img_id})
                        SET i.modality = $modality, i.file_path = '/simulated/path/' + $img_id + '.png'
                        MERGE (p)-[:HAS_IMAGERY]->(i)
                        
                        // Optionnel : Lier l'image à la condition qu'elle révèle
                        WITH i
                        MATCH (c:Condition {name: $cond_name})
                        MERGE (i)-[:REVEALS]->(c)
                    """, p_name=data['patient']['name'], img_id=img['id'], modality=img['modality'], cond_name=img['linked_condition'])

                # F. Génétique
                for hist in data['family_history']:
                    session.run("""
                        MATCH (p:Patient {name: $p_name})
                        MERGE (c:Condition {name: $cond})
                        MERGE (f:Person {type: $rel, related_to_patient: $p_name})
                        MERGE (p)-[:RELATED_TO]->(f)
                        MERGE (f)-[:HAS_CONDITION]->(c)
                        MERGE (p)-[r:HAS_GENETIC_RISK]->(c)
                        SET r.source = $rel
                    """, p_name=data['patient']['name'], cond=hist['condition_concept'], rel=hist['relation'])

                if i % 10 == 0:
                    print(f"   ... {i}/{num_patients} patients traités.")
        
        print("✅ Injection terminée !")

    def close(self):
        self.driver.close()

if __name__ == "__main__":
    sim = MedicalDataSimulator()
    sim.bulk_insert(50) # Tu peux mettre 100 ou 1000 si tu veux stresser la machine !
    sim.close()
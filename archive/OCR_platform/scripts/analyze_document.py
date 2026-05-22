#!/usr/bin/env python3
"""
Script pour analyser un document avec DeepDoctection
Usage: python scripts/analyze_document.py <input_file>
"""

import sys
import os
from pathlib import Path
from datetime import datetime
import deepdoctection as dd
from PIL import Image

def table_to_ascii(table):
    """Convertir un tableau en format ASCII"""
    try:
        from html.parser import HTMLParser
        
        class TableParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.rows = []
                self.current_row = []
                self.current_cell = []
                self.in_table = False
                self.in_row = False
                self.in_cell = False
            
            def handle_starttag(self, tag, attrs):
                if tag == 'table':
                    self.in_table = True
                elif tag == 'tr':
                    self.in_row = True
                    self.current_row = []
                elif tag in ['td', 'th']:
                    self.in_cell = True
                    self.current_cell = []
            
            def handle_endtag(self, tag):
                if tag == 'table':
                    self.in_table = False
                elif tag == 'tr':
                    self.in_row = False
                    if self.current_row:
                        self.rows.append(self.current_row)
                elif tag in ['td', 'th']:
                    self.in_cell = False
                    cell_text = ''.join(self.current_cell).strip()
                    self.current_row.append(cell_text)
            
            def handle_data(self, data):
                if self.in_cell:
                    self.current_cell.append(data)
        
        # Extraire les données du tableau depuis HTML
        rows = []
        
        if hasattr(table, 'html') and table.html:
            parser = TableParser()
            parser.feed(table.html)
            rows = parser.rows
        
        # Si on n'a pas pu extraire les données, retourner un message
        if not rows:
            return "Tableau détecté mais impossible d'extraire la structure"
        
        # Calculer la largeur de chaque colonne
        col_widths = []
        num_cols = max(len(row) for row in rows) if rows else 0
        
        for col in range(num_cols):
            max_width = 0
            for row in rows:
                if col < len(row):
                    max_width = max(max_width, len(str(row[col])))
            col_widths.append(max(max_width, 3))  # Minimum 3 caractères
        
        # Construire le tableau ASCII
        ascii_table = []
        
        # Ligne supérieure
        top_line = "┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐"
        ascii_table.append(top_line)
        
        # Lignes de données
        for i, row in enumerate(rows):
            # Contenu de la ligne
            cells = []
            for col, width in enumerate(col_widths):
                cell_text = str(row[col]) if col < len(row) else ""
                cells.append(f" {cell_text:<{width}} ")
            
            line = "│" + "│".join(cells) + "│"
            ascii_table.append(line)
            
            # Ligne de séparation (sauf pour la dernière ligne)
            if i < len(rows) - 1:
                if i == 0:  # Après l'en-tête
                    sep_line = "├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤"
                else:
                    sep_line = "├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤"
                ascii_table.append(sep_line)
        
        # Ligne inférieure
        bottom_line = "└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘"
        ascii_table.append(bottom_line)
        
        return "\n".join(ascii_table)
    
    except Exception as e:
        return f"Erreur lors de la conversion ASCII: {str(e)}"


def get_next_test_number(base_output_dir="data/output"):
    """Obtenir le prochain numéro de test disponible"""
    if not os.path.exists(base_output_dir):
        return 1
    
    # Lister tous les dossiers test_* existants
    existing_tests = []
    for item in os.listdir(base_output_dir):
        item_path = os.path.join(base_output_dir, item)
        if os.path.isdir(item_path) and item.startswith("test_"):
            try:
                # Extraire le numéro du dossier test_X
                test_num = int(item.split("_")[1])
                existing_tests.append(test_num)
            except (IndexError, ValueError):
                continue
    
    # Retourner le prochain numéro
    if existing_tests:
        return max(existing_tests) + 1
    return 1


def analyze_document(input_path, output_dir=None):
    """Analyser un document et sauvegarder les résultats"""
    
    # Vérifier que le fichier existe
    if not os.path.exists(input_path):
        print(f"❌ Erreur: Le fichier {input_path} n'existe pas")
        return
    
    # Créer un dossier de test numéroté si output_dir n'est pas spécifié
    if output_dir is None:
        base_output_dir = "data/output"
        test_number = get_next_test_number(base_output_dir)
        output_dir = f"{base_output_dir}/test_{test_number}"
        print(f"📁 Création du dossier de test: test_{test_number}")
    
    # Créer le dossier de sortie s'il n'existe pas
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    
    # Nom du fichier sans extension
    file_name = Path(input_path).stem
    
    print(f"🔧 Initialisation de l'analyseur...")
    analyzer = dd.get_dd_analyzer()
    
    print(f"📄 Analyse de: {input_path}")
    
    # Détecter le type de fichier
    file_extension = Path(input_path).suffix.lower()
    
    # Pour les images, charger les bytes
    if file_extension in ['.png', '.jpg', '.jpeg', '.tiff', '.bmp', '.gif', '.webp']:
        print(f"📸 Chargement de l'image en bytes...")
        with open(input_path, 'rb') as f:
            image_bytes = f.read()
        df = analyzer.analyze(path=input_path, bytes=image_bytes)
    else:
        # Pour les PDFs, utiliser directement le path
        print(f"📑 Chargement du PDF...")
        df = analyzer.analyze(path=input_path)
    
    df.reset_state()
    page = next(iter(df))
    
    print(f"\n✅ Analyse terminée !")
    print(f"📦 Éléments détectés: {len(page.layouts)}")
    print(f"📊 Tableaux détectés: {len(page.tables)}")
    
    # Créer un fichier de résumé du test
    test_summary = f"{output_dir}/test_summary.txt"
    with open(test_summary, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("RÉSUMÉ DE L'ANALYSE\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Fichier analysé: {input_path}\n")
        f.write(f"Nom du fichier: {file_name}\n")
        f.write(f"Dossier de sortie: {output_dir}\n")
        f.write(f"Numéro de test: {Path(output_dir).name}\n")
        f.write(f"Date et heure: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write(f"📦 Éléments détectés: {len(page.layouts)}\n")
        f.write(f"📊 Tableaux détectés: {len(page.tables)}\n\n")
        f.write("=" * 80 + "\n")
    print(f"✅ Résumé du test: {test_summary}")
    
    # Sauvegarder l'image annotée
    print(f"\n💾 Sauvegarde des résultats...")
    image = page.viz(show_tables=True, show_layouts=True)
    output_image = f"{output_dir}/{file_name}_annotated.png"
    Image.fromarray(image).save(output_image)
    print(f"✅ Image annotée: {output_image}")
    
    # Sauvegarder le texte extrait
    output_text = f"{output_dir}/{file_name}_text.txt"
    with open(output_text, "w", encoding="utf-8") as f:
        f.write(page.text if page.text else "")
    print(f"✅ Texte extrait: {output_text}")
    
    # Sauvegarder les tableaux en HTML et ASCII
    if page.tables:
        # Créer un fichier avec tous les tableaux en ASCII
        ascii_output = f"{output_dir}/{file_name}_tables_ascii.txt"
        with open(ascii_output, "w", encoding="utf-8") as f:
            f.write(f"Tableaux extraits de: {input_path}\n")
            f.write("=" * 80 + "\n\n")
            
            for i, table in enumerate(page.tables):
                # Sauvegarder HTML
                output_table = f"{output_dir}/{file_name}_table_{i+1}.html"
                with open(output_table, "w", encoding="utf-8") as html_f:
                    html_f.write(table.html)
                print(f"✅ Tableau {i+1} (HTML): {output_table}")
                
                # Ajouter ASCII au fichier combiné
                f.write(f"TABLEAU {i+1}\n")
                f.write("-" * 80 + "\n\n")
                ascii_table = table_to_ascii(table)
                f.write(ascii_table)
                f.write("\n\n" + "=" * 80 + "\n\n")
        
        print(f"✅ Tableaux ASCII: {ascii_output}")
        
        # Afficher le premier tableau en ASCII dans la console
        if page.tables:
            print(f"\n📋 Aperçu du premier tableau (ASCII):")
            print(table_to_ascii(page.tables[0]))
    
    print(f"\n🎉 Analyse terminée ! Résultats dans: {output_dir}")
    
    # Afficher le numéro du test si c'est un dossier test_X
    folder_name = Path(output_dir).name
    if folder_name.startswith("test_"):
        print(f"📁 Numéro de test: {folder_name}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/analyze_document.py <input_file>")
        print("Exemple: python scripts/analyze_document.py data/input/mon_document.pdf")
        sys.exit(1)
    
    input_file = sys.argv[1]
    analyze_document(input_file)
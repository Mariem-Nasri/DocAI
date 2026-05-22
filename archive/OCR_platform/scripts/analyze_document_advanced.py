#!/usr/bin/env python3
"""
Script complet pour analyser un document avec DeepDoctection
Combine l'analyse complète et la reconstruction avancée des tableaux

Usage: python analyze_document_combined.py <input_file> [--rebuild-only]
"""

import sys
import os
from pathlib import Path
from datetime import datetime
import json
import argparse

import deepdoctection as dd
from deepdoctection.analyzer import cfg

from PIL import Image, ImageDraw


# =============================================================================
# MODEL PROFILE
# =============================================================================

def get_model_profile(analyzer):
    profile = {
        "timestamp": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        "configuration": {},
        "pipeline_components": [],
        "models_used": {}
    }

    try:
        profile["configuration"] = cfg.to_dict()
    except Exception:
        profile["configuration"] = str(cfg)

    if hasattr(analyzer, "pipe_component_list"):
        for idx, component in enumerate(analyzer.pipe_component_list):
            comp = {
                "index": idx + 1,
                "name": component.__class__.__name__,
                "type": str(type(component)),
            }
            if hasattr(component, "model"):
                model = component.model
                comp["model"] = {
                    "class": model.__class__.__name__,
                    "type": str(type(model)),
                    "name": getattr(model, "name", None),
                    "model_id": getattr(model, "model_id", None),
                    "categories": getattr(model, "categories", None),
                }
            profile["pipeline_components"].append(comp)

    profile["models_used"] = {
        "layout": {
            "enabled": getattr(cfg, "USE_LAYOUT", None),
            "weights": getattr(cfg.LAYOUT, "WEIGHTS", None) if hasattr(cfg, "LAYOUT") else None,
        },
        "table_segmentation": {
            "enabled": getattr(cfg, "USE_TABLE_SEGMENTATION", None),
            "weights": getattr(cfg.CELL, "WEIGHTS", None) if hasattr(cfg, "CELL") else None,
        },
        "ocr": {
            "enabled": getattr(cfg, "USE_OCR", None),
            "tesseract": getattr(cfg.OCR, "USE_TESSERACT", None) if hasattr(cfg, "OCR") else None,
            "doctr": getattr(cfg.OCR, "USE_DOCTR", None) if hasattr(cfg, "OCR") else None,
        },
        "device": getattr(cfg, "DEVICE", None),
        "library": getattr(cfg, "LIB", None),
    }

    return profile


def save_model_profile(profile, output_dir, file_name):
    json_path = f"{output_dir}/{file_name}_model_profile.json"
    txt_path = f"{output_dir}/{file_name}_model_profile.txt"

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(profile, f, indent=2, default=str)

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("PROFIL DES MODÈLES DEEPDOCTECTION\n")
        f.write("=" * 80 + "\n\n")
        f.write(f"Date: {profile['timestamp']}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("COMPOSANTS DU PIPELINE\n")
        f.write("-" * 80 + "\n\n")
        
        for comp in profile["pipeline_components"]:
            f.write(f"{comp['index']}. {comp['name']}\n")
            if "model" in comp:
                f.write(f"   Modèle: {comp['model'].get('class', 'N/A')}\n")
                if comp['model'].get('name'):
                    f.write(f"   Nom: {comp['model']['name']}\n")
            f.write("\n")
        
        f.write("-" * 80 + "\n")
        f.write("MODÈLES UTILISÉS\n")
        f.write("-" * 80 + "\n\n")
        
        models = profile["models_used"]
        f.write(f"Layout Detection:\n")
        f.write(f"  Activé: {models['layout']['enabled']}\n")
        f.write(f"  Poids: {models['layout']['weights']}\n\n")
        
        f.write(f"Table Segmentation:\n")
        f.write(f"  Activé: {models['table_segmentation']['enabled']}\n")
        f.write(f"  Poids: {models['table_segmentation']['weights']}\n\n")
        
        f.write(f"OCR:\n")
        f.write(f"  Activé: {models['ocr']['enabled']}\n")
        f.write(f"  Tesseract: {models['ocr']['tesseract']}\n")
        f.write(f"  DocTr: {models['ocr']['doctr']}\n\n")
        
        f.write(f"Device: {models['device']}\n")
        f.write(f"Library: {models['library']}\n")

    print(f"✅ Profil JSON: {json_path}")
    print(f"✅ Profil TXT: {txt_path}")


# =============================================================================
# TABLE REBUILDING (ADVANCED)
# =============================================================================

def save_cells_info(table, output_file):
    """Sauvegarder les informations détaillées des cellules avec bbox"""
    
    if not hasattr(table, 'cells') or not table.cells:
        return
    
    cells_data = []
    for idx, cell in enumerate(table.cells):
        cell_info = {
            "cell_id": idx,
            "annotation_id": cell.annotation_id,
            "bbox": list(cell.bbox),
            "text": cell.text,
            "category_name": str(cell.category_name),
        }
        
        # Extraire TOUS les attributs disponibles selon CellType
        # D'après view.py, les attributs disponibles sont:
        try:
            cell_info["row_number"] = cell.row_number
        except:
            cell_info["row_number"] = None
            
        try:
            cell_info["column_number"] = cell.column_number
        except:
            cell_info["column_number"] = None
            
        try:
            cell_info["row_span"] = cell.row_span
        except:
            cell_info["row_span"] = None
            
        try:
            cell_info["column_span"] = cell.column_span
        except:
            cell_info["column_span"] = None
        
        # Vérifier les types de cellules spéciaux via sub_categories
        cell_info["sub_categories"] = [str(k) for k in cell.sub_categories.keys()]
        cell_info["is_column_header"] = any('COLUMN_HEADER' in str(k) for k in cell.sub_categories.keys())
        cell_info["is_row_header"] = any('ROW_HEADER' in str(k) for k in cell.sub_categories.keys())
        cell_info["is_spanning"] = "spanning" in str(cell.category_name).lower()
        
        # Score de confiance
        cell_info["score"] = cell.score
        
        cells_data.append(cell_info)
    
    # Sauvegarder en JSON
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(cells_data, f, indent=2, ensure_ascii=False)
    
    return cells_data


def rebuild_table_with_spans(table):
    """
    Reconstruit un tableau ASCII avec de VRAIES cellules fusionnées :
    - Texte affiché UNE SEULE FOIS
    - Largeur = somme des colonnes couvertes
    - Suppression des séparateurs internes
    """

    if not hasattr(table, "cells") or not table.cells:
        return "Pas de cellules détectées"

    if not hasattr(table, "number_of_rows") or not hasattr(table, "number_of_columns"):
        return "Dimensions du tableau inconnues"

    rows = table.number_of_rows
    cols = table.number_of_columns

    # ------------------------------------------------------------------
    # 1. Construire une grille logique avec spans
    # grid[r][c] = None           → position couverte par un span
    # grid[r][c] = dict           → cellule principale
    # ------------------------------------------------------------------
    grid = [[None for _ in range(cols)] for _ in range(rows)]

    for cell in table.cells:
        try:
            r0 = cell.row_number - 1
            c0 = cell.column_number - 1

            rs = getattr(cell, "row_span", 1) or 1
            cs = getattr(cell, "column_span", 1) or 1

            text = getattr(cell, "text", "") or ""

            is_header = (
                "header" in str(getattr(cell, "category_name", "")).lower()
                or any("HEADER" in str(k) for k in getattr(cell, "sub_categories", {}).keys())
            )

            # Cellule principale
            grid[r0][c0] = {
                "text": text,
                "row_span": rs,
                "col_span": cs,
                "is_header": is_header
            }

            # Marquer les cellules couvertes
            for dr in range(rs):
                for dc in range(cs):
                    r = r0 + dr
                    c = c0 + dc
                    if r < rows and c < cols and not (dr == 0 and dc == 0):
                        grid[r][c] = "SPAN"

        except Exception as e:
            print(f"⚠️ Erreur cellule span: {e}")
            continue

    # ------------------------------------------------------------------
    # 2. Calculer largeurs de colonnes (base)
    # ------------------------------------------------------------------
    col_widths = [5] * cols

    for r in range(rows):
        for c in range(cols):
            cell = grid[r][c]
            if isinstance(cell, dict):
                col_widths[c] = max(col_widths[c], len(cell["text"]))

    # ------------------------------------------------------------------
    # 3. Rendu ASCII avec vraie fusion
    # ------------------------------------------------------------------
    def horizontal_border(left, mid, right, char):
        return left + mid.join(char * (w + 2) for w in col_widths) + right

    lines = []
    lines.append(horizontal_border("┌", "┬", "┐", "─"))

    for r in range(rows):
        line = "│"
        c = 0
        while c < cols:
            cell = grid[r][c]

            if cell == "SPAN":
                c += 1
                continue

            if cell is None:
                line += f" {'':<{col_widths[c]}} │"
                c += 1
                continue

            # Cellule principale
            span_width = sum(col_widths[c + i] + 2 for i in range(cell["col_span"])) - 2
            text = cell["text"]

            if cell["is_header"]:
                content = f"{text:^{span_width}}"
            else:
                content = f"{text:<{span_width}}"

            line += f" {content} │"
            c += cell["col_span"]

        lines.append(line)

        # Séparateurs horizontaux
        if r < rows - 1:
            if r == 0:
                lines.append(horizontal_border("├", "┼", "┤", "═"))
            else:
                lines.append(horizontal_border("├", "┼", "┤", "─"))

    lines.append(horizontal_border("└", "┴", "┘", "─"))

    return "\n".join(lines)




def rebuild_table_with_bbox(table):
    """Reconstruire un tableau en utilisant les positions spatiales des cellules"""
    
    if not hasattr(table, 'cells') or not table.cells:
        return "Pas de cellules détectées"
    
    # Collecter toutes les cellules avec leurs positions
    cells_info = []
    for cell in table.cells:
        if not hasattr(cell, 'bbox'):
            continue
            
        bbox = cell.bbox
        x1, y1, x2, y2 = bbox[0], bbox[1], bbox[2], bbox[3]
        
        cell_data = {
            'bbox': (x1, y1, x2, y2),
            'center_x': (x1 + x2) / 2,
            'center_y': (y1 + y2) / 2,
            'text': getattr(cell, 'text', ""),
            'is_header': 'header' in str(getattr(cell, 'category_name', "")).lower(),
            'is_spanning': 'spanning' in str(getattr(cell, 'category_name', "")).lower(),
            'row_number': getattr(cell, 'row_number', None),
            'column_number': getattr(cell, 'column_number', None),
        }
        cells_info.append(cell_data)
    
    if not cells_info:
        return "Pas de bbox disponibles"
    
    # Trier par position verticale (Y) puis horizontale (X)
    cells_info.sort(key=lambda c: (c['center_y'], c['center_x']))
    
    # Détecter les lignes en groupant par Y similaire (tolérance)
    rows = []
    current_row = []
    y_tolerance = 10  # pixels de tolérance
    
    for cell in cells_info:
        if not current_row:
            current_row = [cell]
        else:
            # Vérifier si cette cellule est sur la même ligne
            avg_y = sum(c['center_y'] for c in current_row) / len(current_row)
            if abs(cell['center_y'] - avg_y) < y_tolerance:
                current_row.append(cell)
            else:
                # Nouvelle ligne
                current_row.sort(key=lambda c: c['center_x'])
                rows.append(current_row)
                current_row = [cell]
    
    # Ajouter la dernière ligne
    if current_row:
        current_row.sort(key=lambda c: c['center_x'])
        rows.append(current_row)
    
    # Calculer les largeurs de colonnes
    max_cols = max(len(row) for row in rows)
    col_widths = [0] * max_cols
    
    for row in rows:
        for idx, cell in enumerate(row):
            if idx < max_cols:
                col_widths[idx] = max(col_widths[idx], len(cell['text']))
    
    col_widths = [max(w, 5) for w in col_widths]
    
    # Générer le tableau ASCII
    lines = []
    
    # Ligne supérieure
    lines.append("┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐")
    
    # Lignes de données
    for r_idx, row in enumerate(rows):
        cells = []
        for c_idx in range(max_cols):
            if c_idx < len(row):
                cell = row[c_idx]
                text = cell['text']
                width = col_widths[c_idx]
                
                # Formater selon type
                if cell['is_header']:
                    cells.append(f" {text:^{width}} ")  # Centré
                else:
                    cells.append(f" {text:<{width}} ")  # Gauche
            else:
                # Cellule vide
                cells.append(f" {'':<{col_widths[c_idx]}} ")
        
        lines.append("│" + "│".join(cells) + "│")
        
        # Ligne de séparation
        if r_idx < len(rows) - 1:
            if r_idx == 0:  # Après première ligne (souvent header)
                lines.append("├" + "┼".join("═" * (w + 2) for w in col_widths) + "┤")
            else:
                lines.append("├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤")
    
    # Ligne inférieure
    lines.append("└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘")
    
    return "\n".join(lines)


def rebuild_table_properly(table):
    """Reconstruire un tableau en gérant correctement les cellules fusionnées"""
    
    if not hasattr(table, 'cells') or not table.cells:
        return "Pas de cellules détectées"
    
    if not hasattr(table, 'number_of_rows') or not hasattr(table, 'number_of_columns'):
        return "Dimensions du tableau inconnues"
    
    # Créer une grille vide
    rows = table.number_of_rows
    cols = table.number_of_columns
    grid = [[{"text": "", "is_header": False, "spanning": False} 
             for _ in range(cols)] for _ in range(rows)]
    
    # Remplir la grille avec les cellules
    for cell in table.cells:
        try:
            row = cell.row_number - 1  # 0-indexed
            col = cell.column_number - 1
            
            # Vérifier si c'est une cellule header
            is_header = 'header' in str(cell.category_name).lower()
            
            # Vérifier si c'est une cellule fusionnée
            is_spanning = 'spanning' in str(cell.category_name).lower()
            
            # Obtenir le texte
            text = cell.text if hasattr(cell, 'text') else ""
            
            grid[row][col] = {
                "text": text,
                "is_header": is_header,
                "spanning": is_spanning
            }
            
        except (IndexError, AttributeError) as e:
            print(f"⚠️  Erreur cellule: {e}")
            continue
    
    # Générer le tableau ASCII
    lines = []
    col_widths = []
    
    # Calculer largeurs colonnes
    for c in range(cols):
        max_w = 0
        for r in range(rows):
            max_w = max(max_w, len(grid[r][c]["text"]))
        col_widths.append(max(max_w, 5))
    
    # Ligne supérieure
    lines.append("┌" + "┬".join("─" * (w + 2) for w in col_widths) + "┐")
    
    # Lignes de données
    for r in range(rows):
        cells = []
        for c in range(cols):
            cell_data = grid[r][c]
            text = cell_data["text"]
            width = col_widths[c]
            
            # Formater selon type
            if cell_data["is_header"]:
                cells.append(f" {text:^{width}} ")  # Centré pour headers
            else:
                cells.append(f" {text:<{width}} ")  # Gauche pour données
        
        lines.append("│" + "│".join(cells) + "│")
        
        # Ligne de séparation
        if r < rows - 1:
            if r == 0:  # Après header
                lines.append("├" + "┼".join("═" * (w + 2) for w in col_widths) + "┤")
            else:
                lines.append("├" + "┼".join("─" * (w + 2) for w in col_widths) + "┤")
    
    # Ligne inférieure
    lines.append("└" + "┴".join("─" * (w + 2) for w in col_widths) + "┘")
    
    return "\n".join(lines)


# =============================================================================
# TABLE TO ASCII CONVERSION (FALLBACK)
# =============================================================================

def table_to_ascii(table):
    """Convertir un tableau en format ASCII (méthode de repli)"""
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
        
        # Si pas de HTML, essayer avec csv
        if not rows and hasattr(table, 'csv'):
            rows = table.csv
        
        # Si toujours pas de données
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


# =============================================================================
# CELL VISUALIZATION
# =============================================================================

def visualize_table_cells(page, output_path):
    """Visualiser les cellules détectées dans les tableaux"""
    
    if page.image is None:
        print("⚠️  Pas d'image disponible pour la visualisation")
        return
    
    img = Image.fromarray(page.image).copy()
    draw = ImageDraw.Draw(img)

    for t_idx, table in enumerate(page.tables):
        if not hasattr(table, 'cells') or not table.cells:
            print(f"⚠️  Table {t_idx+1}: aucune cellule détectée")
            continue

        print(f"✅ Table {t_idx+1}: {len(table.cells)} cellules")

        for c_idx, cell in enumerate(table.cells):
            # cell.bbox retourne [x1, y1, x2, y2]
            bbox = cell.bbox
            x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
            
            # Dessiner le rectangle
            draw.rectangle(
                [(x1, y1), (x2, y2)],
                outline="lime",
                width=2
            )
            
            # Numéro de cellule
            draw.text((x1 + 2, y1 + 2), f"C{c_idx}", fill="lime")
            
            # Row/Col si disponible
            try:
                row_num = getattr(cell, 'row_number', None)
                col_num = getattr(cell, 'column_number', None)
                if row_num is not None and col_num is not None:
                    draw.text(
                        (x1 + 2, y1 + 15),
                        f"R{row_num}C{col_num}",
                        fill="yellow"
                    )
            except:
                pass

    img.save(output_path)
    print(f"🧩 Visualisation des cellules : {output_path}")


# =============================================================================
# UTILS
# =============================================================================

def get_next_test_number(base_output_dir="data/output"):
    if not os.path.exists(base_output_dir):
        return 1

    tests = []
    for d in os.listdir(base_output_dir):
        if d.startswith("test_"):
            try:
                tests.append(int(d.split("_")[1]))
            except Exception:
                pass
    return max(tests) + 1 if tests else 1


# =============================================================================
# MAIN ANALYSIS
# =============================================================================

def analyze_document(input_path, output_dir=None, rebuild_only=False):
    if not os.path.exists(input_path):
        print(f"❌ Fichier introuvable: {input_path}")
        return

    if output_dir is None:
        test_id = get_next_test_number()
        output_dir = f"data/output/test_{test_id}"
        print(f"📁 Création du dossier: {output_dir}")

    Path(output_dir).mkdir(parents=True, exist_ok=True)
    file_name = Path(input_path).stem

    print("🔧 Initialisation de l'analyseur DeepDoctection...")
    analyzer = dd.get_dd_analyzer(
        config_overwrite=[
            "USE_TABLE_REFINEMENT=True",  # ← CRUCIAL !
        ]
    )

    if not rebuild_only:
        print("📊 Sauvegarde du profil des modèles...")
        profile = get_model_profile(analyzer)
        save_model_profile(profile, output_dir, file_name)

    print(f"📄 Analyse: {input_path}")
    with open(input_path, "rb") as f:
        df = analyzer.analyze(path=input_path, bytes=f.read())

    df.reset_state()
    page = next(iter(df))

    print(f"\n✅ Analyse terminée !")
    print(f"📦 Layouts: {len(page.layouts)}")
    print(f"📊 Tableaux: {len(page.tables)}")

    if not rebuild_only:
        # Image annotée
        annotated = page.viz(show_tables=True, show_layouts=True)
        annotated_path = f"{output_dir}/{file_name}_annotated.png"
        Image.fromarray(annotated).save(annotated_path)
        print(f"✅ Image annotée: {annotated_path}")

        # Visualisation des cellules
        if page.tables:
            cells_path = f"{output_dir}/{file_name}_cells.png"
            visualize_table_cells(page, cells_path)

        # Texte
        text_path = f"{output_dir}/{file_name}_text.txt"
        with open(text_path, "w", encoding="utf-8") as f:
            f.write(page.text or "")
        print(f"✅ Texte sauvegardé: {text_path}")

    # Tableaux (HTML + ASCII standard + REBUILT)
    if page.tables:
        # Fichier ASCII combiné avec TOUTES les méthodes
        ascii_output = f"{output_dir}/{file_name}_tables_ascii.txt"
        with open(ascii_output, "w", encoding="utf-8") as f:
            f.write(f"Tableaux extraits de: {input_path}\n")
            f.write("=" * 80 + "\n\n")
            
            for i, table in enumerate(page.tables):
                if not rebuild_only:
                    # HTML
                    if hasattr(table, 'html') and table.html:
                        html_path = f"{output_dir}/{file_name}_table_{i+1}.html"
                        with open(html_path, "w", encoding="utf-8") as html_f:
                            html_f.write(table.html)
                        print(f"✅ HTML Tableau {i+1}: {html_path}")
                    else:
                        print(f"⚠️  Tableau {i+1}: HTML non disponible")
                
                # Informations sur le tableau
                f.write(f"{'=' * 80}\n")
                f.write(f"TABLEAU {i+1}\n")
                f.write(f"{'=' * 80}\n\n")
                
                if hasattr(table, 'number_of_rows') and hasattr(table, 'number_of_columns'):
                    f.write(f"Dimensions: {table.number_of_rows} lignes × {table.number_of_columns} colonnes\n")
                if hasattr(table, 'cells'):
                    f.write(f"Cellules détectées: {len(table.cells)}\n")
                f.write("\n")
                
                # Méthode 1: ASCII standard (HTML-based)
                f.write(f"{'─' * 80}\n")
                f.write(f"MÉTHODE 1: Reconstruction standard (basée sur HTML)\n")
                f.write(f"{'─' * 80}\n\n")
                ascii_table = table_to_ascii(table)
                f.write(ascii_table)
                f.write("\n\n")
                
                # Méthode 2: Reconstruction par row/col numbers
                f.write(f"{'─' * 80}\n")
                f.write(f"MÉTHODE 2: Reconstruction par numéros de lignes/colonnes\n")
                f.write(f"{'─' * 80}\n\n")
                rebuilt_standard = rebuild_table_properly(table)
                f.write(rebuilt_standard)
                f.write("\n\n")
                
                # Méthode 3: Reconstruction spatiale (bbox)
                f.write(f"{'─' * 80}\n")
                f.write(f"MÉTHODE 3: Reconstruction spatiale (positions bbox)\n")
                f.write(f"{'─' * 80}\n\n")
                rebuilt_bbox = rebuild_table_with_bbox(table)
                f.write(rebuilt_bbox)
                f.write("\n\n")
                
                # Méthode 4: Reconstruction avec spans
                f.write(f"{'─' * 80}\n")
                f.write(f"MÉTHODE 4: Reconstruction avec gestion des cellules fusionnées (RECOMMANDÉE)\n")
                f.write(f"{'─' * 80}\n\n")
                rebuilt_spans = rebuild_table_with_spans(table)
                f.write(rebuilt_spans)
                f.write("\n\n")
                
                f.write("=" * 80 + "\n\n")
        
        if not rebuild_only:
            print(f"✅ Tableaux ASCII (4 méthodes): {ascii_output}")
        
        # Reconstruction avancée des tableaux
        print("\n🔄 Reconstruction avancée des tableaux...")
        rebuilt_dir = Path(output_dir) / "rebuilt_tables"
        rebuilt_dir.mkdir(exist_ok=True)
        
        for idx, table in enumerate(page.tables):
            print(f"\n{'=' * 80}")
            print(f"TABLEAU {idx + 1} (RECONSTRUCTION AVANCÉE)")
            print(f"{'=' * 80}")
            
            if hasattr(table, 'number_of_rows') and hasattr(table, 'number_of_columns'):
                print(f"Lignes: {table.number_of_rows}")
                print(f"Colonnes: {table.number_of_columns}")
            
            if hasattr(table, 'cells'):
                print(f"Cellules: {len(table.cells)}")
            
            print()
            
            # Sauvegarder les infos des cellules avec bbox
            cells_json_file = rebuilt_dir / f"table_{idx+1}_cells_info.json"
            cells_data = save_cells_info(table, cells_json_file)
            if cells_data:
                print(f"💾 Cellules sauvegardées: {cells_json_file}")
                
                # Afficher un résumé des spans détectés
                spans_found = [c for c in cells_data if (c.get('row_span') and c['row_span'] > 1) or 
                                                         (c.get('column_span') and c['column_span'] > 1)]
                if spans_found:
                    print(f"📐 {len(spans_found)} cellule(s) fusionnée(s) détectée(s)")
            
            # Méthode 1: Reconstruction par numéros de lignes/colonnes
            print("\n🔧 Méthode 1: Reconstruction par numéros de lignes/colonnes")
            rebuilt_standard = rebuild_table_properly(table)
            print(rebuilt_standard)
            
            # Sauvegarder méthode 1
            output_file_1 = rebuilt_dir / f"table_{idx+1}_rebuilt_standard.txt"
            with open(output_file_1, "w", encoding="utf-8") as f:
                f.write(f"TABLEAU {idx + 1} - RECONSTRUCTION PAR NUMÉROS\n")
                f.write(f"{'=' * 80}\n\n")
                if hasattr(table, 'number_of_rows'):
                    f.write(f"Lignes: {table.number_of_rows}\n")
                if hasattr(table, 'number_of_columns'):
                    f.write(f"Colonnes: {table.number_of_columns}\n")
                if hasattr(table, 'cells'):
                    f.write(f"Cellules: {len(table.cells)}\n")
                f.write("\n")
                f.write(rebuilt_standard)
            
            # Méthode 2: Reconstruction spatiale avec bbox
            print("\n🔧 Méthode 2: Reconstruction spatiale (bbox)")
            rebuilt_bbox = rebuild_table_with_bbox(table)
            print(rebuilt_bbox)
            
            # Sauvegarder méthode 2
            output_file_2 = rebuilt_dir / f"table_{idx+1}_rebuilt_bbox.txt"
            with open(output_file_2, "w", encoding="utf-8") as f:
                f.write(f"TABLEAU {idx + 1} - RECONSTRUCTION SPATIALE (BBOX)\n")
                f.write(f"{'=' * 80}\n\n")
                f.write("Méthode: Positionnement spatial des cellules\n")
                f.write("Les cellules sont triées par position Y puis X\n\n")
                f.write(rebuilt_bbox)
            
            # Méthode 3: Reconstruction avec gestion des spans
            print("\n🔧 Méthode 3: Reconstruction avec gestion des cellules fusionnées")
            rebuilt_spans = rebuild_table_with_spans(table)
            print(rebuilt_spans)
            
            # Sauvegarder méthode 3
            output_file_3 = rebuilt_dir / f"table_{idx+1}_rebuilt_spans.txt"
            with open(output_file_3, "w", encoding="utf-8") as f:
                f.write(f"TABLEAU {idx + 1} - RECONSTRUCTION AVEC SPANS\n")
                f.write(f"{'=' * 80}\n\n")
                f.write("Méthode: Gestion complète de row_span et col_span\n")
                if hasattr(table, 'number_of_rows'):
                    f.write(f"Lignes: {table.number_of_rows}\n")
                if hasattr(table, 'number_of_columns'):
                    f.write(f"Colonnes: {table.number_of_columns}\n")
                f.write("\n")
                f.write(rebuilt_spans)
            
            print(f"\n✅ Sauvegardés:")
            print(f"   - Standard:  {output_file_1}")
            print(f"   - Spatial:   {output_file_2}")
            print(f"   - Avec spans: {output_file_3}")
            print(f"   - Cells info: {cells_json_file}")
        
        # Afficher le premier tableau reconstruit dans la console
        if page.tables and not rebuild_only:
            print(f"\n📋 Aperçu du premier tableau (reconstruction avec spans):")
            print(rebuild_table_with_spans(page.tables[0]))

    print(f"\n🎉 TERMINÉ — Résultats dans {output_dir}")


# =============================================================================
# ENTRY POINT
# =============================================================================

def main():
    parser = argparse.ArgumentParser(
        description="Analyser un document avec DeepDoctection (analyse complète + reconstruction de tableaux)"
    )
    parser.add_argument("input_file", help="Fichier d'entrée à analyser")
    parser.add_argument(
        "--rebuild-only",
        action="store_true",
        help="Ne faire que la reconstruction des tableaux (pas d'images annotées ni de profil)"
    )
    parser.add_argument(
        "--output-dir",
        help="Répertoire de sortie personnalisé (par défaut: data/output/test_N)"
    )
    
    args = parser.parse_args()
    
    analyze_document(args.input_file, args.output_dir, args.rebuild_only)


if __name__ == "__main__":
    main()
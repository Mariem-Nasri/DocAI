#!/bin/bash
# setup.sh — run once to configure your Groq API key
# Usage: bash setup.sh

echo ""
echo "═══════════════════════════════════════════════"
echo "  Financial Pipeline — Setup"
echo "═══════════════════════════════════════════════"
echo ""

# 1. Install Python deps
echo "[1/3] Installing Python packages..."
pip install groq pdfplumber requests --quiet
echo "  ✓ Packages installed"

# 2. API key setup
echo ""
echo "[2/3] Groq API Key Setup"
echo "  Get your FREE key at: https://console.groq.com"
echo "  (No credit card required)"
echo ""
read -p "  Paste your Groq API key (gsk_...): " GROQ_KEY

if [ -z "$GROQ_KEY" ]; then
    echo "  ⚠  No key entered. Set it manually later:"
    echo "     export GROQ_API_KEY='gsk_...'"
else
    # Add to ~/.bashrc for permanent access
    if ! grep -q "GROQ_API_KEY" ~/.bashrc; then
        echo "" >> ~/.bashrc
        echo "# Groq API key for financial pipeline" >> ~/.bashrc
        echo "export GROQ_API_KEY='$GROQ_KEY'" >> ~/.bashrc
        echo "  ✓ Key saved to ~/.bashrc (permanent)"
    fi
    export GROQ_API_KEY="$GROQ_KEY"
    echo "  ✓ Key set for this session"
fi

# 3. Test connection
echo ""
echo "[3/3] Testing Groq connection..."
python3 -c "
import os
os.environ.get('GROQ_API_KEY', '')
try:
    from groq import Groq
    client = Groq(api_key=os.environ.get('GROQ_API_KEY',''))
    r = client.chat.completions.create(
        model='llama-3.1-8b-instant',
        messages=[{'role':'user','content':'Reply with OK only'}],
        max_tokens=5
    )
    print('  ✓ Groq connected:', r.choices[0].message.content.strip())
except Exception as e:
    print('  ✗ Connection failed:', e)
"

echo ""
echo "═══════════════════════════════════════════════"
echo "  Ready! Run your pipeline:"
echo ""
echo "  # If you have an OCR text file already:"
echo "  python run_pipeline.py --ocr inputs/full_report.txt --keys inputs/keys.json"
echo ""
echo "  # If you have a PDF:"
echo "  python run_pipeline.py --pdf my_agreement.pdf --keys inputs/keys.json"
echo "═══════════════════════════════════════════════"
echo ""

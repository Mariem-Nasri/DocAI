#!/bin/bash
# OCR Benchmark Quick-Start Helper
# Run this script to automatically test your models and generate reports

set -e

# Colors
GREEN='\033[92m'
YELLOW='\033[93m'
RED='\033[91m'
BOLD='\033[1m'
RESET='\033[0m'

# Paths
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OCR_DIR="$PROJECT_ROOT/ocr"
DATA_DIR="$PROJECT_ROOT/data"
BENCHMARK_DIR="$DATA_DIR/benchmark_results"
INPUT_DIR="$DATA_DIR/input"

# Create directories
mkdir -p "$BENCHMARK_DIR"

# Choose Python interpreter
PYTHON_CMD=python
if ! command -v "$PYTHON_CMD" >/dev/null 2>&1; then
    if command -v python3 >/dev/null 2>&1; then
        PYTHON_CMD=python3
    else
        echo -e "${RED}✗ Python interpreter not found. Please install Python 3 and ensure it is in PATH.${RESET}"
        exit 1
    fi
fi

# Print header
echo -e "${BOLD}═══════════════════════════════════════════════════════════════════${RESET}"
echo -e "${BOLD}OCR MODELS BENCHMARKING QUICK-START${RESET}"
echo -e "${BOLD}═══════════════════════════════════════════════════════════════════${RESET}\n"

# Function: Run benchmark
run_benchmark() {
    local test_file="$1"
    local models="${2:-all}"
    local scenario_name="$3"

    if [ ! -f "$test_file" ]; then
        echo -e "${RED}✗ Test file not found: $test_file${RESET}"
        return 1
    fi

    echo -e "${GREEN}Running benchmark...${RESET}"
    echo "File: $(basename $test_file)"
    echo "Size: $(du -h "$test_file" | cut -f1)"
    echo ""

    if [ "$models" == "all" ]; then
        "$PYTHON_CMD" "$OCR_DIR/benchmark_all_models.py" --pdf "$test_file"
    else
        "$PYTHON_CMD" "$OCR_DIR/benchmark_all_models.py" --pdf "$test_file" --models $models
    fi

    echo -e "\n${GREEN}✓ Benchmark complete!${RESET}\n"
}

# Function: Generate reports
generate_reports() {
    local json_file="$1"
    local format="${2:-all}"

    if [ ! -f "$json_file" ]; then
        echo -e "${RED}✗ JSON file not found: $json_file${RESET}"
        return 1
    fi

    echo -e "${GREEN}Generating reports...${RESET}"
    "$PYTHON_CMD" "$OCR_DIR/generate_report.py" --json "$json_file" --format "$format"
    echo -e "\n${GREEN}✓ Reports generated!${RESET}\n"
}

# Main menu
show_menu() {
    echo -e "${BOLD}Select an option:${RESET}\n"
    echo "1) Quick benchmark (production models only)"
    echo "2) Full benchmark (all available models)"
    echo "3) Custom benchmark (choose models)"
    echo "4) Generate reports from existing results"
    echo "5) Run all benchmarks & generate reports"
    echo "6) View benchmark README"
    echo "0) Exit"
    echo ""
    read -p "Enter choice [0-6]: " choice
}

# Handle menu choices
case "${1:-}" in
    "quick")
        echo -e "${BOLD}Quick Benchmark (Production Models)${RESET}\n"
        test_file="$INPUT_DIR/Test2.pdf"
        if [ -f "$test_file" ]; then
            run_benchmark "$test_file" "glmocr lighton" "quick"
            latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
            if [ -n "$latest_json" ]; then
                generate_reports "$latest_json" "markdown"
            fi
        else
            echo -e "${YELLOW}⚠ No test file found. Please provide a PDF in $INPUT_DIR${RESET}"
        fi
        ;;
    
    "full")
        echo -e "${BOLD}Full Benchmark (All Models)${RESET}\n"
        test_file="$INPUT_DIR/Test2.pdf"
        if [ -f "$test_file" ]; then
            run_benchmark "$test_file" "all" "full"
            latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
            if [ -n "$latest_json" ]; then
                generate_reports "$latest_json" "all"
            fi
        else
            echo -e "${YELLOW}⚠ No test file found. Please provide a PDF in $INPUT_DIR${RESET}"
        fi
        ;;
    
    "report")
        echo -e "${BOLD}Generate Reports from Results${RESET}\n"
        latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
        if [ -n "$latest_json" ]; then
            echo "Latest benchmark: $(basename $latest_json)"
            generate_reports "$latest_json" "all"
        else
            echo -e "${RED}✗ No benchmark results found in $BENCHMARK_DIR${RESET}"
        fi
        ;;
    
    "help")
        cat "$OCR_DIR/BENCHMARK_README.md"
        ;;
    
    *)
        # Interactive menu
        while true; do
            show_menu
            
            case $choice in
                1)
                    echo ""
                    test_file="$INPUT_DIR/Test2.pdf"
                    if [ -f "$test_file" ]; then
                        run_benchmark "$test_file" "glmocr lighton" "quick"
                        latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
                        if [ -n "$latest_json" ]; then
                            read -p "Generate reports? (y/n): " -n 1 -r
                            echo
                            if [[ $REPLY =~ ^[Yy]$ ]]; then
                                generate_reports "$latest_json" "markdown"
                            fi
                        fi
                    else
                        echo -e "${YELLOW}⚠ No test file found at $test_file${RESET}"
                    fi
                    ;;
                
                2)
                    echo ""
                    test_file="$INPUT_DIR/Test2.pdf"
                    if [ -f "$test_file" ]; then
                        run_benchmark "$test_file" "all" "full"
                        latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
                        if [ -n "$latest_json" ]; then
                            read -p "Generate reports? (y/n): " -n 1 -r
                            echo
                            if [[ $REPLY =~ ^[Yy]$ ]]; then
                                generate_reports "$latest_json" "all"
                            fi
                        fi
                    else
                        echo -e "${YELLOW}⚠ No test file found at $test_file${RESET}"
                    fi
                    ;;
                
                3)
                    echo ""
                    echo "Available models:"
                    echo "  glmocr, lighton, tesseract, doctr, paddleocr, yolo11, tatr"
                    echo "  neoxie, pdfmd, visionfusion, ocrmypdf"
                    echo ""
                    read -p "Enter model names (space-separated): " models
                    test_file="$INPUT_DIR/Test2.pdf"
                    if [ -f "$test_file" ]; then
                        run_benchmark "$test_file" "$models" "custom"
                    else
                        read -p "Enter path to test file: " test_file
                        run_benchmark "$test_file" "$models" "custom"
                    fi
                    ;;
                
                4)
                    echo ""
                    ls -lh "$BENCHMARK_DIR"/*.json 2>/dev/null | tail -5 || echo "No results found"
                    echo ""
                    read -p "Enter path to JSON file: " json_file
                    if [ -f "$json_file" ]; then
                        echo "Select format:"
                        echo "  1) Markdown"
                        echo "  2) LaTeX"
                        echo "  3) Comparison matrix"
                        echo "  4) All formats"
                        read -p "Enter choice [1-4]: " fmt_choice
                        case $fmt_choice in
                            1) generate_reports "$json_file" "markdown" ;;
                            2) generate_reports "$json_file" "latex" ;;
                            3) generate_reports "$json_file" "matrix" ;;
                            4) generate_reports "$json_file" "all" ;;
                            *) echo "Invalid choice" ;;
                        esac
                    fi
                    ;;
                
                5)
                    echo ""
                    echo -e "${BOLD}Running Full Benchmark Suite...${RESET}\n"
                    test_file="$INPUT_DIR/Test2.pdf"
                    if [ -f "$test_file" ]; then
                        run_benchmark "$test_file" "all" "full_suite"
                        latest_json=$(ls -t "$BENCHMARK_DIR"/*.json 2>/dev/null | head -1)
                        if [ -n "$latest_json" ]; then
                            echo -e "${GREEN}Generating all report formats...${RESET}"
                            generate_reports "$latest_json" "all"
                            echo -e "${GREEN}✓ Complete benchmark suite finished!${RESET}"
                            echo ""
                            echo "Generated files:"
                            ls -lh "$BENCHMARK_DIR"/report.* 2>/dev/null || echo "  (reports in $BENCHMARK_DIR)"
                        fi
                    else
                        echo -e "${YELLOW}⚠ No test file found. Please add a PDF to $INPUT_DIR${RESET}"
                    fi
                    ;;
                
                6)
                    cat "$OCR_DIR/BENCHMARK_README.md" | less
                    ;;
                
                0)
                    echo -e "\n${GREEN}Goodbye!${RESET}\n"
                    exit 0
                    ;;
                
                *)
                    echo -e "${RED}Invalid choice${RESET}"
                    ;;
            esac
            
            echo ""
            read -p "Press Enter to continue..."
            clear
        done
        ;;
esac

echo -e "${BOLD}Benchmark results saved to: $BENCHMARK_DIR${RESET}"
echo -e "${GREEN}✓ Done!${RESET}\n"

#!/bin/bash
###############################################################################
# Pre-Flight Check Script
# Quick verification before running the full PoC
###############################################################################

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${BLUE}        PRE-FLIGHT CHECK - Firecracker PoC${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}\n"

# Check 1: KVM Module
echo -n "Checking KVM module... "
if lsmod | grep -q kvm; then
    echo -e "${GREEN}✓ Loaded${NC}"
else
    echo -e "${YELLOW}⚠ Not loaded${NC}"
    echo "  Attempting to load..."
    if grep -q "vmx" /proc/cpuinfo; then
        sudo modprobe kvm_intel 2>/dev/null && echo -e "  ${GREEN}✓ Loaded kvm_intel${NC}" || echo -e "  ${RED}✗ Failed to load kvm_intel${NC}"
    elif grep -q "svm" /proc/cpuinfo; then
        sudo modprobe kvm_amd 2>/dev/null && echo -e "  ${GREEN}✓ Loaded kvm_amd${NC}" || echo -e "  ${RED}✗ Failed to load kvm_amd${NC}"
    else
        echo -e "  ${RED}✗ CPU doesn't support virtualization${NC}"
        exit 1
    fi
fi

# Check 2: /dev/kvm
echo -n "Checking /dev/kvm... "
if [[ -e /dev/kvm ]]; then
    echo -e "${GREEN}✓ Exists${NC}"
    
    # Check permissions
    if [[ -r /dev/kvm && -w /dev/kvm ]]; then
        echo -e "  ${GREEN}✓ Accessible${NC}"
    else
        echo -e "  ${YELLOW}⚠ Not accessible, attempting to fix...${NC}"
        sudo chmod 666 /dev/kvm && echo -e "  ${GREEN}✓ Fixed${NC}" || echo -e "  ${RED}✗ Failed${NC}"
    fi
else
    echo -e "${RED}✗ Not found${NC}"
    exit 1
fi

# Check 3: Python
echo -n "Checking Python... "
if command -v python3 &>/dev/null; then
    PY_VERSION=$(python3 --version | cut -d' ' -f2)
    echo -e "${GREEN}✓ Version $PY_VERSION${NC}"
else
    echo -e "${RED}✗ Not found${NC}"
    exit 1
fi

# Check 4: Internet connectivity (for downloads)
echo -n "Checking internet... "
if ping -c 1 -W 2 8.8.8.8 &>/dev/null; then
    echo -e "${GREEN}✓ Connected${NC}"
else
    echo -e "${YELLOW}⚠ No connection (may need for downloads)${NC}"
fi

# Check 5: Disk space
echo -n "Checking disk space... "
AVAILABLE=$(df -BM . | tail -1 | awk '{print $4}' | sed 's/M//')
if [[ $AVAILABLE -gt 500 ]]; then
    echo -e "${GREEN}✓ ${AVAILABLE}MB available${NC}"
else
    echo -e "${YELLOW}⚠ Only ${AVAILABLE}MB available (need ~300MB)${NC}"
fi

# Summary
echo -e "\n${BLUE}═══════════════════════════════════════════════════════${NC}"
echo -e "${GREEN}✓ Pre-flight checks complete!${NC}"
echo -e "${BLUE}═══════════════════════════════════════════════════════${NC}\n"

echo "Next steps:"
echo "  1. Run: ${YELLOW}sudo ./setup.sh${NC}"
echo "  2. Then: ${YELLOW}sudo python3 firecracker_poc.py${NC}"
echo ""

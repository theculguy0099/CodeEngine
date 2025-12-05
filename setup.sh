#!/bin/bash
###############################################################################
# Firecracker PoC Setup Script
# 
# This script automates the setup process for the Firecracker code execution
# engine proof of concept.
#
# Usage: ./setup.sh
###############################################################################

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Helper functions
print_header() {
    echo -e "\n${BLUE}========================================${NC}"
    echo -e "${BLUE}$1${NC}"
    echo -e "${BLUE}========================================${NC}\n"
}

print_success() {
    echo -e "${GREEN}✓${NC} $1"
}

print_error() {
    echo -e "${RED}✗${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

print_info() {
    echo -e "${BLUE}ℹ${NC} $1"
}

# Check if running on Linux
check_os() {
    print_header "Checking Operating System"
    
    if [[ "$OSTYPE" != "linux-gnu"* ]]; then
        print_error "This script requires Linux"
        print_info "Firecracker requires KVM, which is only available on Linux"
        exit 1
    fi
    
    print_success "Running on Linux"
}

# Check architecture
check_architecture() {
    print_header "Checking Architecture"
    
    ARCH=$(uname -m)
    if [[ "$ARCH" != "x86_64" && "$ARCH" != "aarch64" ]]; then
        print_error "Unsupported architecture: $ARCH"
        print_info "Firecracker supports x86_64 and aarch64 only"
        exit 1
    fi
    
    print_success "Architecture: $ARCH"
}

# Check KVM
check_kvm() {
    print_header "Checking KVM Support"
    
    # Check if KVM module is loaded
    if ! lsmod | grep -q kvm; then
        print_warning "KVM module not loaded"
        print_info "Attempting to load KVM module..."
        
        if grep -q "vmx" /proc/cpuinfo; then
            sudo modprobe kvm_intel || print_warning "Could not load kvm_intel"
        elif grep -q "svm" /proc/cpuinfo; then
            sudo modprobe kvm_amd || print_warning "Could not load kvm_amd"
        else
            print_error "CPU does not support virtualization"
            print_info "Enable VT-x (Intel) or AMD-V in BIOS"
            exit 1
        fi
    fi
    
    print_success "KVM module loaded"
    
    # Check if /dev/kvm exists
    if [[ ! -e /dev/kvm ]]; then
        print_error "/dev/kvm does not exist"
        exit 1
    fi
    
    print_success "/dev/kvm exists"
    
    # Check if we have access to /dev/kvm
    if [[ ! -r /dev/kvm || ! -w /dev/kvm ]]; then
        print_warning "/dev/kvm not accessible"
        print_info "Attempting to grant access..."
        
        if sudo chmod 666 /dev/kvm; then
            print_success "Access granted to /dev/kvm"
        else
            print_error "Could not grant access to /dev/kvm"
            print_info "Run manually: sudo chmod 666 /dev/kvm"
            exit 1
        fi
    else
        print_success "/dev/kvm accessible"
    fi
}

# Check Python
check_python() {
    print_header "Checking Python"
    
    if ! command -v python3 &> /dev/null; then
        print_error "Python 3 not found"
        print_info "Install with: sudo apt install python3 python3-pip"
        exit 1
    fi
    
    PYTHON_VERSION=$(python3 --version | cut -d' ' -f2 | cut -d'.' -f1,2)
    REQUIRED_VERSION="3.8"
    
    if (( $(echo "$PYTHON_VERSION < $REQUIRED_VERSION" | bc -l) )); then
        print_error "Python $PYTHON_VERSION found, but $REQUIRED_VERSION+ required"
        exit 1
    fi
    
    print_success "Python $PYTHON_VERSION"
}

# Install Python dependencies
install_dependencies() {
    print_header "Installing Python Dependencies"
    
    if [[ ! -f requirements.txt ]]; then
        print_warning "requirements.txt not found, skipping"
        return
    fi
    
    print_info "Installing packages..."
    pip3 install --user -q -r requirements.txt
    
    print_success "Dependencies installed"
}

# Download Firecracker binary
download_firecracker() {
    print_header "Setting up Firecracker Binary"
    
    # Check if Firecracker already exists
    if command -v firecracker &> /dev/null; then
        FC_VERSION=$(firecracker --version | head -n1)
        print_success "Firecracker already installed: $FC_VERSION"
        return
    fi
    
    print_info "Downloading Firecracker..."
    
    ARCH=$(uname -m)
    FC_VERSION="v1.10.1"
    FC_URL="https://github.com/firecracker-microvm/firecracker/releases/download/${FC_VERSION}/firecracker-${FC_VERSION}-${ARCH}.tgz"
    
    # Download to temp directory
    TMP_DIR=$(mktemp -d)
    cd "$TMP_DIR"
    
    if wget -q --show-progress "$FC_URL"; then
        tar xzf "firecracker-${FC_VERSION}-${ARCH}.tgz"
        
        # Move to /usr/local/bin
        BINARY="release-${FC_VERSION}-${ARCH}/firecracker-${FC_VERSION}-${ARCH}"
        sudo mv "$BINARY" /usr/local/bin/firecracker
        sudo chmod +x /usr/local/bin/firecracker
        
        cd - > /dev/null
        rm -rf "$TMP_DIR"
        
        print_success "Firecracker installed to /usr/local/bin/firecracker"
    else
        print_error "Failed to download Firecracker"
        print_info "Download manually from: $FC_URL"
        exit 1
    fi
}

# Create assets directory
setup_directories() {
    print_header "Setting up Directories"
    
    mkdir -p assets
    print_success "Created ./assets directory"
}

# Run validation
validate_setup() {
    print_header "Validating Setup"
    
    # Check Firecracker
    if command -v firecracker &> /dev/null; then
        print_success "Firecracker: $(firecracker --version | head -n1)"
    else
        print_error "Firecracker not found in PATH"
    fi
    
    # Check KVM access
    if [[ -r /dev/kvm && -w /dev/kvm ]]; then
        print_success "KVM: Accessible"
    else
        print_error "KVM: Not accessible"
    fi
    
    # Check Python
    print_success "Python: $(python3 --version)"
    
    # Check dependencies
    if python3 -c "import requests" 2>/dev/null; then
        print_success "Dependencies: Installed"
    else
        print_warning "Dependencies: Not installed (will be installed on first run)"
    fi
}

# Main execution
main() {
    echo -e "\n${BLUE}"
    cat << "EOF"
    ______ _                               _             
    |  ___(_)                             | |            
    | |_   _ _ __ ___  ___ _ __ __ _  ___| | _____ _ __ 
    |  _| | | '__/ _ \/ __| '__/ _` |/ __| |/ / _ \ '__|
    | |   | | | |  __/ (__| | | (_| | (__|   <  __/ |   
    \_|   |_|_|  \___|\___|_|  \__,_|\___|_|\_\___|_|   
                                                          
            Scalable Code Execution Engine Setup
EOF
    echo -e "${NC}\n"
    
    # Run checks
    check_os
    check_architecture
    check_kvm
    check_python
    
    # Setup
    install_dependencies
    download_firecracker
    setup_directories
    
    # Validate
    validate_setup
    
    # Final message
    print_header "Setup Complete!"
    
    echo -e "\n${GREEN}You're all set!${NC}\n"
    echo "Next steps:"
    echo "  1. Run the basic PoC:"
    echo "     ${YELLOW}sudo python3 firecracker_poc.py${NC}"
    echo ""
    echo "  2. Or run the advanced PoC:"
    echo "     ${YELLOW}sudo python3 firecracker_advanced_poc.py${NC}"
    echo ""
    echo "  3. Read the design document:"
    echo "     ${YELLOW}cat DESIGN.md${NC}"
    echo ""
    
    print_info "Assets (kernel & rootfs) will be downloaded automatically on first run"
    print_info "Note: Sudo is required for KVM access"
    
    echo ""
}

# Run main function
main "$@"

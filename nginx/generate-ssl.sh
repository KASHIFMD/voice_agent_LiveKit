#!/bin/bash

# Generate self-signed SSL certificate for HTTPS
# This is for development/testing only. Use proper certificates in production.

SSL_DIR="./ssl"
mkdir -p "$SSL_DIR"

echo "Generating self-signed SSL certificate..."
echo "This certificate is for development/testing only."
echo ""

# Generate private key
openssl genrsa -out "$SSL_DIR/key.pem" 2048

# Generate certificate signing request and self-sign it
openssl req -new -x509 -key "$SSL_DIR/key.pem" -out "$SSL_DIR/cert.pem" -days 365 \
    -subj "/C=US/ST=State/L=City/O=Organization/CN=172.29.186.35" \
    -addext "subjectAltName=IP:172.29.186.35,DNS:172.29.186.35"

echo ""
echo "SSL certificate generated successfully!"
echo "Certificate: $SSL_DIR/cert.pem"
echo "Private Key: $SSL_DIR/key.pem"
echo ""
echo "Note: Browsers will show a security warning for self-signed certificates."
echo "You'll need to accept the certificate in your browser to proceed."

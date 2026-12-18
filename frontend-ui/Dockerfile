FROM node:18-alpine AS builder

WORKDIR /app

# Accept build arguments for React environment variables
ARG REACT_APP_BACKEND_URL=http://localhost:8002

# Set environment variables for build
ENV REACT_APP_BACKEND_URL=$REACT_APP_BACKEND_URL

# Copy package files
COPY package*.json ./

# Install dependencies
RUN npm install --legacy-peer-deps

# Copy source code
COPY . .

# Build app using npx to ensure proper execution
RUN npx react-scripts build

# Production stage
FROM node:18-alpine

WORKDIR /app

# Install serve to run the application
RUN npm install -g serve

# Copy built app from builder
COPY --from=builder /app/build ./build

# Expose port
EXPOSE 3000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD wget --no-verbose --tries=1 --spider http://localhost:3000/ || exit 1

# Run application with no-cache headers for development
CMD ["serve", "-s", "build", "-l", "3000", "--no-clipboard", "--single"]

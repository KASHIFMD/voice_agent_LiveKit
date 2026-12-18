/**
 * Authentication Service
 * Handles login, signup, and token management
 * Updated: 2026-03-04 - Backend URL fixed to port 8002
 */

class AuthService {
  constructor(backendUrl = null) {
    // Auto-detect backend URL based on current host
    // If accessed via HTTPS (through nginx), use same host without port (nginx handles routing)
    // If accessed via HTTP directly (localhost), use port 8002
    if (backendUrl) {
      this.backendUrl = backendUrl;
    } else if (process.env.REACT_APP_BACKEND_URL && !process.env.REACT_APP_BACKEND_URL.includes('localhost')) {
      // Use env var if it's not localhost (production build)
      this.backendUrl = process.env.REACT_APP_BACKEND_URL;
    } else {
      // Auto-detect: use same host as frontend
      const currentHost = window.location.hostname;
      const protocol = window.location.protocol;
      const currentPort = window.location.port;
      
      // If localhost, use port 8002 directly
      if (currentHost === 'localhost' || currentHost === '127.0.0.1') {
        this.backendUrl = "http://localhost:8002";
      } else {
        // If accessed via HTTPS (through nginx), use same host without port
        // If accessed via HTTP directly, use port 8002
        if (protocol === 'https:') {
          // HTTPS -> backend through nginx (no port needed)
          this.backendUrl = `${protocol}//${currentHost}`;
        } else {
          // HTTP -> direct connection to backend
          this.backendUrl = `${protocol}//${currentHost}:8002`;
        }
      }
    }
    console.log(`[AuthService] Backend URL initialized to: ${this.backendUrl}`);
    console.log(`[AuthService] Current protocol: ${window.location.protocol}`);
    console.log(`[AuthService] Current hostname: ${window.location.hostname}`);
    console.log(`[AuthService] Current port: ${window.location.port || 'default'}`);
    this.token = localStorage.getItem("auth_token");
  }

  /**
   * Sign up new user
   */
  async signup(username, email, password) {
    try {
      const url = `${this.backendUrl}/auth/signup`;
      console.log(`[AuthService] Signup request to: ${url}`);
      console.log(`[AuthService] Backend URL: ${this.backendUrl}`);
      
      const response = await fetch(url, {
        method: "POST",
        headers: { 
          "Content-Type": "application/json",
          "Cache-Control": "no-cache"
        },
        body: JSON.stringify({ username, email, password }),
        mode: "cors", // Explicitly set CORS mode
        cache: "no-store" // Prevent caching
      });

      console.log(`[AuthService] Signup response status: ${response.status}`);
      
      if (!response.ok) {
        const errorText = await response.text();
        console.error(`[AuthService] Signup error response: ${errorText}`);
        throw new Error(errorText || `Signup failed with status ${response.status}`);
      }

      const data = await response.json();
      console.log(`[AuthService] Signup successful:`, data);
      return data;
    } catch (error) {
      console.error("[AuthService] Signup error:", error);
      console.error("[AuthService] Error details:", {
        message: error.message,
        name: error.name,
        stack: error.stack,
        backendUrl: this.backendUrl
      });
      
      // Provide more helpful error message
      if (error.message === "Failed to fetch" || error.name === "TypeError") {
        throw new Error(`Cannot connect to backend at ${this.backendUrl}. Please check if the backend is running and accessible.`);
      }
      throw error;
    }
  }

  /**
   * Login user
   */
  async login(username, password) {
    try {
      const url = `${this.backendUrl}/auth/login`;
      console.log(`[AuthService] Login request to: ${url}`);
      console.log(`[AuthService] Backend URL: ${this.backendUrl}`);
      
      const response = await fetch(url, {
        method: "POST",
        headers: { 
          "Content-Type": "application/json",
          "Cache-Control": "no-cache"
        },
        body: JSON.stringify({ username, password }),
        mode: "cors",
        cache: "no-store"
      });

      console.log(`[AuthService] Login response status: ${response.status}`);

      if (!response.ok) {
        // Try to get the actual error message from the backend
        let errorMessage = "Invalid credentials";
        try {
          const errorData = await response.json();
          errorMessage = errorData.detail || errorData.message || errorMessage;
        } catch (e) {
          const errorText = await response.text();
          if (errorText) {
            try {
              const errorJson = JSON.parse(errorText);
              errorMessage = errorJson.detail || errorJson.message || errorMessage;
            } catch (parseError) {
              errorMessage = errorText || errorMessage;
            }
          }
        }
        console.error(`[AuthService] Login error response: ${errorMessage}`);
        throw new Error(errorMessage);
      }

      const data = await response.json();
      console.log(`[AuthService] Login successful`);
      this.token = data.access_token;
      localStorage.setItem("auth_token", this.token);

      return data;
    } catch (error) {
      console.error("[AuthService] Login error:", error);
      console.error("[AuthService] Error details:", {
        message: error.message,
        name: error.name,
        stack: error.stack,
        backendUrl: this.backendUrl
      });
      
      // Provide more helpful error message for connection issues
      if (error.message === "Failed to fetch" || error.name === "TypeError") {
        throw new Error(`Cannot connect to backend at ${this.backendUrl}. Please check if the backend is running and accessible.`);
      }
      throw error;
    }
  }

  /**
   * Get session token for voice communication
   */
  async getSessionToken() {
    try {
      const response = await fetch(`${this.backendUrl}/session/token`, {
        method: "POST",
        headers: {
          "Authorization": `Bearer ${this.token}`,
          "Content-Type": "application/json"
        }
      });

      if (!response.ok) {
        throw new Error("Failed to get session token");
      }

      return await response.json();
    } catch (error) {
      console.error("Session token error:", error);
      throw error;
    }
  }

  /**
   * Logout user
   */
  logout() {
    this.token = null;
    localStorage.removeItem("auth_token");
  }

  /**
   * Check if user is authenticated
   */
  isAuthenticated() {
    return !!this.token;
  }

  /**
   * Get current token
   */
  getToken() {
    return this.token;
  }
}

export default new AuthService();

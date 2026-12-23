import React, { useState, useEffect } from "react";
import authService from "../services/auth";
import VoiceWidget from "../components/VoiceWidget";
import "./VoicePage.css";

export default function VoicePage() {
  const [isAuthenticated, setIsAuthenticated] = useState(false);
  const [showSignup, setShowSignup] = useState(false);
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  useEffect(() => {
    if (authService.isAuthenticated()) {
      setIsAuthenticated(true);
    }
  }, []);

  const handleLogin = async (e) => {
    e.preventDefault();
    try {
      setError("");
      setIsLoading(true);
      await authService.login(username, password);
      setIsAuthenticated(true);
      setUsername("");
      setPassword("");
    } catch (err) {
      setError(err.message);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSignup = async (e) => {
    e.preventDefault();
    try {
      setError("");
      setIsLoading(true);
      console.log("[VoicePage] Attempting signup...");
      await authService.signup(username, email, password);
      console.log("[VoicePage] Signup successful, logging in...");
      // After signup, login automatically
      await authService.login(username, password);
      setIsAuthenticated(true);
      setUsername("");
      setEmail("");
      setPassword("");
      setShowSignup(false);
    } catch (err) {
      console.error("[VoicePage] Signup error:", err);
      setError(err.message || "Signup failed. Please check console for details.");
    } finally {
      setIsLoading(false);
    }
  };

  const handleLogout = () => {
    authService.logout();
    setIsAuthenticated(false);
    setUsername("");
    setPassword("");
    setEmail("");
  };

  if (!isAuthenticated) {
    return (
      <div className="voice-page">
        <div className="auth-container">
          <h1>🎤 Voice Assistant</h1>
          <p className="subtitle">Talk to an intelligent AI assistant in real-time</p>

          <div className="auth-card">
            <h2>{showSignup ? "Sign Up" : "Login"}</h2>

            {error && <div className="error-message">{error}</div>}

            <form onSubmit={showSignup ? handleSignup : handleLogin}>
              <input
                type="text"
                placeholder="Username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
              />

              {showSignup && (
                <input
                  type="email"
                  placeholder="Email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                />
              )}

              <input
                type="password"
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />

              <button type="submit" disabled={isLoading}>
                {isLoading ? "Loading..." : showSignup ? "Sign Up" : "Login"}
              </button>
            </form>

            <p className="toggle-auth">
              {showSignup ? "Have an account? " : "No account? "}
              <button
                type="button"
                onClick={() => setShowSignup(!showSignup)}
                className="link-button"
              >
                {showSignup ? "Login" : "Sign Up"}
              </button>
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="voice-page authenticated">
      <header className="page-header">
        <h1>🎤 Voice Assistant</h1>
        <div className="page-header-actions">
          <a className="btn-monitor" href="/noise" target="_blank" rel="noreferrer">
            Noise monitor
          </a>
          <button onClick={handleLogout} className="btn-logout">
            Logout
          </button>
        </div>
      </header>

      <main className="page-content">
        <VoiceWidget />
      </main>

      <footer className="page-footer">
        <p>© 2024 Voice Assistant. All rights reserved.</p>
      </footer>
    </div>
  );
}

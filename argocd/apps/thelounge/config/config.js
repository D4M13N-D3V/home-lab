"use strict";

// Anything not listed here keeps The Lounge's own default.
module.exports = {
	// Everyone needs a login, and there is no sign-up page.
	public: false,
	// Traefik and Cloudflare sit in front and pass on the visitor's address.
	reverseProxy: true,
	// Don't let links posted in chat make this server open pages.
	prefetch: false,
	fileUpload: {enable: false},
	// Keeps the history, and makes it searchable.
	messageStorage: ["sqlite"],
};

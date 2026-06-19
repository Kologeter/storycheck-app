# Sitemap Generation for Different Environments

This document explains how sitemap generation works in different environments (development and production) when using Docker Compose.

## Overview

The application generates different sitemap files based on the environment it's running in:

- **Production**: `sitemap.xml` with URLs pointing to `https://example.com`
- **Development**: `sitemap.dev.xml` with URLs pointing to `https://dev.example.com`
- **Test**: `sitemap.test.xml` with URLs pointing to `https://test.example.com`

## How It Works

### 1. Sitemap Generation

The sitemap is generated during the build process by the `scripts/generate-sitemap.js` script. This script:

- Uses the `REACT_APP_SITE` environment variable to determine the domain
- Generates the appropriate sitemap file based on the domain
- Creates a copy in `sitemap.xml` for local development if in a dev or test environment

### 2. Environment Detection

The environment is detected based on the `REACT_APP_SITE` environment variable, which is set in the `.env` files:

- `.env.prod`: `REACT_APP_SITE=https://example.com` (production)
- `.env.dev`: `REACT_APP_SITE=https://test.example.com` (development/test)

### 3. Docker Compose Setup

The Docker Compose files specify which environment file to use:

- `docker-compose.yml`: Uses `.env.dev` for development
- `docker-compose.prod.yml`: Uses `.env.prod` for production

### 4. Client-Side Sitemap Handling

The client-side `src/utils/sitemap.js` utility:

- Selects the appropriate sitemap file based on the hostname
- Updates the canonical URL based on the environment

## Running in Different Environments

- **Development**: Run `./run_dev.sh` to start the application in development mode
- **Production**: Run `./run_prod.sh` to start the application in production mode

## Files

- `scripts/generate-sitemap.js`: Generates the sitemap files
- `src/utils/sitemap.js`: Client-side utility for handling sitemaps
- `public/sitemap.xml`: Production sitemap
- `public/sitemap.dev.xml`: Development sitemap
- `public/sitemap.test.xml`: Test sitemap

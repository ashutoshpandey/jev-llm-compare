# emitter/Dockerfile
FROM node:20-alpine

WORKDIR /app

# Copy dependency files
COPY package*.json ./
RUN npm install

# Copy application code
COPY app.js ./

# Expose the web port
EXPOSE 3000

# Start the application
CMD ["node", "app.js"]
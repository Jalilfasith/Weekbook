FROM nginx:stable-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html app.js style.css weekbook-template.xlsx /usr/share/nginx/html/
EXPOSE 8080


pipeline {
    agent { label 'weekbook-ec2' }

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
    }

    environment {
        COMPOSE_PROJECT_NAME = 'weekbook'
        TMPDIR = '/home/ubuntu/jenkins-tmp'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('CI - Testing') {
            steps {
                sh 'python3 -m venv .venv'
                sh '.venv/bin/pip install -r api/requirements.txt'
                sh '.venv/bin/python -m unittest discover -s api -v'
            }
        }

        stage('CI - Build') {
            steps {
                sh 'docker compose --env-file /home/ubuntu/Weekbook/.env config --quiet'
                sh 'docker compose --env-file /home/ubuntu/Weekbook/.env build'
            }
        }

        stage('CD - Deploy') {
            steps {
                sh 'docker compose --env-file /home/ubuntu/Weekbook/.env up -d --no-build --wait --wait-timeout 120'
            }
        }

        stage('CD - Verify') {
            steps {
                sh 'docker compose --env-file /home/ubuntu/Weekbook/.env ps'
                sh 'curl -fsS http://127.0.0.1:8181/ -o /dev/null'
            }
        }
    }
}

pipeline {
    agent { label 'weekbook-ec2' }

    options {
        disableConcurrentBuilds()
    }

    stages {
        stage('Build') {
            steps {
                dir('/home/ubuntu/Weekbook') {
                    sh 'git pull --ff-only origin main'
                    sh 'docker compose build'
                }
            }
        }

        stage('Deploy') {
            steps {
                dir('/home/ubuntu/Weekbook') {
                    sh 'docker compose up -d --wait'
                    sh 'docker compose ps'
                }
            }
        }
    }
}

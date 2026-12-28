pipeline {
    agent {
        kubernetes {
            defaultContainer 'jnlp'
        }
    }

    options {
        timestamps()
        timeout(time: 10, unit: 'MINUTES')
        skipDefaultCheckout(true)
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Verify Environment') {
            steps {
                sh '''
                    echo "Running inside Kubernetes"
                    hostname
                    pwd
                    git --version
                '''
            }
        }

        stage('Test') {
            steps {
                echo 'Jenkins pipeline is working!'
            }
        }
    }

    post {
        success {
            echo 'Pipeline completed successfully'
        }

        failure {
            echo 'Pipeline failed'
        }
    }
}
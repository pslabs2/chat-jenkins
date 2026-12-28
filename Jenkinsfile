pipeline {
    agent {
        kubernetes {
            defaultContainer 'jnlp'

            yaml '''
apiVersion: v1
kind: Pod
spec:
  securityContext:
    runAsUser: 1000
    runAsGroup: 1000
    fsGroup: 1000

  containers:
    - name: frontend
      image: node:22-bookworm
      command: ["cat"]
      tty: true
      resources:
        requests:
          cpu: 250m
          memory: 512Mi
        limits:
          cpu: "2"
          memory: 2Gi

    - name: backend
      image: ghcr.io/astral-sh/uv:python3.12-bookworm-slim
      command: ["cat"]
      tty: true
      resources:
        requests:
          cpu: 250m
          memory: 256Mi
        limits:
          cpu: "1"
          memory: 1Gi
'''
        }
    }

    options {
        timestamps()
        timeout(time: 15, unit: 'MINUTES')
        disableConcurrentBuilds(abortPrevious: true)
        skipDefaultCheckout(true)

        buildDiscarder(logRotator(
            daysToKeepStr: '14',
            numToKeepStr: '10',
            artifactNumToKeepStr: '5'
        ))
    }

    environment {
        CI = 'true'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Continuous Integration') {
            parallel {
                stage('Frontend') {
                    steps {
                        container('frontend') {
                            dir('frontend') {
                                sh '''
                                    npm ci --cache .npm-cache
                                    npm run lint

                                    mkdir -p reports
                                    npm test -- \
                                        --reporter=default \
                                        --reporter=junit \
                                        --outputFile=reports/junit.xml

                                    npm run build
                                '''
                            }
                        }
                    }
                }

                stage('Backend') {
                    steps {
                        container('backend') {
                            dir('backend') {
                                sh '''
                                    export UV_CACHE_DIR="$PWD/.uv-cache"
                                    export UV_LINK_MODE=copy

                                    uv sync --locked

                                    uv run --no-sync ruff check .
                                    uv run --no-sync ruff format --check .

                                    mkdir -p reports
                                    uv run --no-sync pytest \
                                        --junitxml=reports/junit.xml

                                    uv build --wheel
                                '''
                            }
                        }
                    }
                }
            }
        }
    }

    post {
        always {
            junit(
                testResults: '**/reports/junit.xml',
                allowEmptyResults: true
            )
        }

        success {
            archiveArtifacts(
                artifacts: 'frontend/dist/**,backend/dist/**',
                fingerprint: true
            )

            echo 'CI completed successfully'
        }

        failure {
            echo 'CI failed. Check the pipeline logs.'
        }
    }
}

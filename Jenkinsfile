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
        timeout(time: 30, unit: 'MINUTES')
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

        stage('Publish container images') {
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
    - name: docker
      image: docker:29-cli
      command: ["cat"]
      tty: true
      env:
        - name: DOCKER_HOST
          value: tcp://localhost:2375
        - name: DOCKER_TLS_CERTDIR
          value: ""
        - name: DOCKER_CONFIG
          value: /tmp/.docker

    - name: docker-daemon
      image: docker:29-dind
      command: ["dockerd-entrypoint.sh"]
      args: ["--host=tcp://0.0.0.0:2375"]
      env:
        - name: DOCKER_TLS_CERTDIR
          value: ""
      securityContext:
        privileged: true
        runAsUser: 0
      resources:
        requests:
          cpu: 250m
          memory: 512Mi
        limits:
          cpu: "2"
          memory: 2Gi
'''
                }
            }
            when {
                beforeAgent true
                anyOf {
                    branch 'main'
                    tag pattern: 'v*', comparator: 'GLOB'
                }
            }
            steps {
                script {
                    def scmVars = checkout scm

                    if (!scmVars.GIT_COMMIT) {
                        error('Unable to determine Git commit SHA')
                    }

                    env.GIT_COMMIT = scmVars.GIT_COMMIT
                    echo "Publishing commit: ${env.GIT_COMMIT}"
                }

                container('docker') {
                    withCredentials([usernamePassword(
                        credentialsId: 'ghcr-publish',
                        usernameVariable: 'GHCR_USERNAME',
                        passwordVariable: 'GHCR_TOKEN'
                    )]) {
                        sh '''
                            set -eu

                            if [ -n "${TAG_NAME:-}" ]; then
                                image_tag="$TAG_NAME"
                            else
                                : "${GIT_COMMIT:?GIT_COMMIT is not set}"
                                image_tag="sha-$(printf '%s' "$GIT_COMMIT" | cut -c1-7)"
                            fi
                            echo "Publishing image tag: $image_tag"

                            attempt=0
                            until docker info >/dev/null 2>&1; do
                                attempt=$((attempt + 1))
                                if [ "$attempt" -ge 30 ]; then
                                    echo "Docker daemon did not become ready" >&2
                                    exit 1
                                fi
                                sleep 2
                            done

                            mkdir -p "$DOCKER_CONFIG"
                            printf '%s' "$GHCR_TOKEN" |
                                docker login ghcr.io --username "$GHCR_USERNAME" --password-stdin
                            trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT

                            for component in backend frontend; do
                                image="ghcr.io/pslabs2/chat-jenkins-$component"
                                docker build --pull --tag "$image:$image_tag" "$component"
                                docker push "$image:$image_tag"

                                if [ "${BRANCH_NAME:-}" = "main" ]; then
                                    docker tag "$image:$image_tag" "$image:latest"
                                    docker push "$image:latest"
                                fi
                            done
                        '''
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

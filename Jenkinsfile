pipeline {
    agent none

    options {
        timestamps()
        timeout(time: 45, unit: 'MINUTES')
        // Finish a release transaction before starting the next main build.
        disableConcurrentBuilds()
        disableRestartFromStage()
        skipDefaultCheckout(true)
        skipStagesAfterUnstable()
        buildDiscarder(logRotator(
            daysToKeepStr: '14', numToKeepStr: '10', artifactNumToKeepStr: '5'
        ))
    }

    environment {
        CI = 'true'
        IMAGE_PREFIX = 'ghcr.io/pslabs2/chat-jenkins'
    }

    stages {
        stage('Continuous Integration') {
            agent {
                kubernetes {
                    defaultContainer 'jnlp'
                    yaml '''
apiVersion: v1
kind: Pod
spec:
  automountServiceAccountToken: false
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
        requests: {cpu: 250m, memory: 512Mi}
        limits: {cpu: "2", memory: 2Gi}
    - name: backend
      image: ghcr.io/astral-sh/uv:python3.12-bookworm-slim
      command: ["cat"]
      tty: true
      resources:
        requests: {cpu: 250m, memory: 256Mi}
        limits: {cpu: "1", memory: 1Gi}
    - name: tooling
      image: python:3.12-bookworm
      command: ["cat"]
      tty: true
      resources:
        requests: {cpu: 100m, memory: 128Mi}
        limits: {cpu: "1", memory: 512Mi}
'''
                }
            }
            stages {
                stage('Checkout and plan') {
                    steps {
                        checkout scm
                        container('tooling') {
                            sh '''
                                mkdir -p .ci-state
                                python -m pip install --disable-pip-version-check --no-cache-dir --target .ci-state/deps -r ci/requirements.txt
                                export PYTHONPATH="$PWD/.ci-state/deps"
                                python -m unittest discover -s ci -p 'test_*.py'
                                python ci/gitops.py plan
                            '''
                            script {
                                env.SOURCE_SHA = sh(
                                    script: 'git rev-parse HEAD', returnStdout: true
                                ).trim()
                                env.TEST_COMPONENTS = sh(
                                    script: "python -c 'import json; print(\" \".join(json.load(open(\".ci-state/plan.json\"))[\"test\"]))'",
                                    returnStdout: true
                                ).trim()
                                env.RELEASE_COMPONENTS = sh(
                                    script: "python -c 'import json; print(\" \".join(json.load(open(\".ci-state/plan.json\"))[\"release\"]))'",
                                    returnStdout: true
                                ).trim()
                            }
                        }
                        stash name: 'release-plan', includes: '.ci-state/plan.json'
                    }
                }
                stage('Component checks') {
                    parallel {
                        stage('Frontend') {
                            when {
                                expression { (env.TEST_COMPONENTS ?: '').tokenize().contains('frontend') }
                            }
                            steps {
                                container('frontend') {
                                    dir('frontend') {
                                        sh '''
                                            npm ci --cache .npm-cache
                                            npm run lint
                                            mkdir -p reports
                                            npm test -- --reporter=default --reporter=junit --outputFile=reports/junit.xml
                                            npm run build
                                        '''
                                    }
                                }
                            }
                        }
                        stage('Backend') {
                            when {
                                expression { (env.TEST_COMPONENTS ?: '').tokenize().contains('backend') }
                            }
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
                                            uv run --no-sync pytest --junitxml=reports/junit.xml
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
                    junit testResults: '**/reports/junit.xml', allowEmptyResults: true
                }
                success {
                    archiveArtifacts artifacts: 'frontend/dist/**,backend/dist/**',
                        fingerprint: true, allowEmptyArchive: true
                }
            }
        }

        stage('Container delivery') {
            when {
                beforeAgent true
                expression {
                    env.BRANCH_NAME == 'main' && !env.CHANGE_ID &&
                        (env.RELEASE_COMPONENTS ?: '').trim() != ''
                }
            }
            agent {
                kubernetes {
                    defaultContainer 'jnlp'
                    yaml '''
apiVersion: v1
kind: Pod
spec:
  automountServiceAccountToken: false
  # The homelab k3d nodes are amd64. Build single-platform archives.
  nodeSelector:
    kubernetes.io/arch: amd64
  securityContext:
    runAsUser: 1000
    runAsGroup: 1000
    fsGroup: 1000
  containers:
    - name: buildkit
      image: moby/buildkit:v0.29.0-rootless
      command: ["cat"]
      tty: true
      env:
        - name: BUILDKITD_FLAGS
          value: "--oci-worker-no-process-sandbox --oci-worker-snapshotter=native"
      securityContext:
        runAsNonRoot: true
        seccompProfile:
          type: Unconfined
        appArmorProfile:
          type: Unconfined
      volumeMounts:
        - name: buildkit-state
          mountPath: /home/user/.local/share/buildkit
      resources:
        requests: {cpu: 500m, memory: 512Mi, ephemeral-storage: 1Gi}
        limits: {cpu: "2", memory: 2Gi, ephemeral-storage: 8Gi}
    - name: trivy
      image: ghcr.io/aquasecurity/trivy:0.75.0
      command: ["cat"]
      tty: true
      resources:
        requests: {cpu: 250m, memory: 256Mi}
        limits: {cpu: "1", memory: 1Gi}
    - name: crane
      image: gcr.io/go-containerregistry/crane/debug:v0.21.3
      command: ["/busybox/cat"]
      tty: true
      resources:
        requests: {cpu: 100m, memory: 128Mi}
        limits: {cpu: "1", memory: 512Mi}
  volumes:
    - name: buildkit-state
      emptyDir:
        sizeLimit: 8Gi
'''
                }
            }
            stages {
                stage('Checkout release revision') {
                    steps {
                        checkout scm
                        unstash 'release-plan'
                        sh '''
                            test "$(git rev-parse HEAD)" = "$SOURCE_SHA"
                            test "$(git ls-remote https://github.com/pslabs2/chat-jenkins.git refs/heads/main | cut -f1)" = "$SOURCE_SHA"
                            mkdir -p .ci-state/images .ci-state/reports
                        '''
                    }
                }
                stage('Build images') {
                    steps {
                        container('buildkit') {
                            sh '''
                                for component in $RELEASE_COMPONENTS; do
                                    buildctl-daemonless.sh build --frontend dockerfile.v0 --local context="$PWD/$component" --local dockerfile="$PWD/$component" --opt platform=linux/amd64 --output "type=docker,name=$IMAGE_PREFIX-$component:sha-$SOURCE_SHA,dest=$PWD/.ci-state/images/$component.tar"
                                done
                            '''
                        }
                    }
                }
                stage('Scan images') {
                    steps {
                        container('trivy') {
                            sh '''
                                status=0
                                for component in $RELEASE_COMPONENTS; do
                                    report=".ci-state/reports/$component-trivy.txt"
                                    trivy image --cache-dir .ci-state/trivy-cache --scanners vuln --severity HIGH,CRITICAL --exit-code 1 --format table --output "$report" --input ".ci-state/images/$component.tar" || status=1
                                    if [ -f "$report" ]; then cat "$report"; fi
                                done
                                exit "$status"
                            '''
                        }
                    }
                }
                stage('Publish scanned images') {
                    steps {
                        container(name: 'crane', shell: '/busybox/sh') {
                            withCredentials([usernamePassword(
                                credentialsId: 'ghcr-publish',
                                usernameVariable: 'GHCR_USERNAME',
                                passwordVariable: 'GHCR_PASSWORD'
                            )]) {
                                sh '''
                                    set +x
                                    umask 077
                                    export DOCKER_CONFIG="$(mktemp -d)"
                                    trap 'rm -rf "$DOCKER_CONFIG"' EXIT
                                    printf '%s' "$GHCR_PASSWORD" | crane auth login ghcr.io -u "$GHCR_USERNAME" --password-stdin
                                    for component in $RELEASE_COMPONENTS; do
                                        repo="$IMAGE_PREFIX-$component"
                                        crane push ".ci-state/images/$component.tar" "$repo:sha-$SOURCE_SHA" --image-refs ".ci-state/$component.ref"
                                        ref="$(cat ".ci-state/$component.ref")"
                                        digest="${ref##*@}"
                                        echo "$digest" | grep -Eq '^sha256:[a-f0-9]{64}$'
                                        printf '%s\n' "$digest" > ".ci-state/$component.digest"
                                    done
                                '''
                            }
                            // Use an empty auth config. New GHCR packages are private
                            // until the owner makes them public in GitHub settings.
                            sh '''
                                set +x
                                export DOCKER_CONFIG="$(mktemp -d)"
                                trap 'rm -rf "$DOCKER_CONFIG"' EXIT
                                for component in $RELEASE_COMPONENTS; do
                                    digest="$(cat ".ci-state/$component.digest")"
                                    if ! crane manifest "$IMAGE_PREFIX-$component@$digest" >/dev/null; then
                                        echo "Image is not anonymously accessible. Make the GHCR package public, then rerun main."
                                        exit 1
                                    fi
                                done
                            '''
                        }
                        stash name: 'published-digests', includes: '.ci-state/*.digest'
                    }
                }
            }
            post {
                always {
                    archiveArtifacts artifacts: '.ci-state/reports/*.txt,.ci-state/*.digest',
                        fingerprint: true, allowEmptyArchive: true
                }
            }
        }

        stage('Propose GitOps deployment') {
            when {
                beforeAgent true
                expression { env.BRANCH_NAME == 'main' && !env.CHANGE_ID }
            }
            agent {
                kubernetes {
                    defaultContainer 'jnlp'
                    yaml '''
apiVersion: v1
kind: Pod
spec:
  automountServiceAccountToken: false
  securityContext:
    runAsUser: 1000
    runAsGroup: 1000
    fsGroup: 1000
  containers:
    - name: tooling
      image: python:3.12-bookworm
      command: ["cat"]
      tty: true
      resources:
        requests: {cpu: 100m, memory: 128Mi}
        limits: {cpu: "1", memory: 512Mi}
'''
                }
            }
            steps {
                checkout scm
                unstash 'release-plan'
                script {
                    if ((env.RELEASE_COMPONENTS ?: '').trim()) {
                        unstash 'published-digests'
                    }
                }
                container('tooling') {
                    sh 'python -m pip install --disable-pip-version-check --no-cache-dir --target .ci-state/deps -r ci/requirements.txt'
                    withCredentials([
                        string(
                            credentialsId: 'infra-gitops', 
                            variable: 'INFRA_TOKEN'
                            )
                        ]) {
                        sh '''
                            set +x
                            export PYTHONPATH="$PWD/.ci-state/deps"
                            python ci/gitops.py propose
                        '''
                    }
                }
            }
        }
    }

    post {
        success { echo 'CI/CD completed. Any generated infra PR still requires manual approval.' }
        failure { echo 'CI/CD failed; inspect the failed stage and reports.' }
    }
}

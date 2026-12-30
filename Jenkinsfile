@Library('jenkins-shared-library') _

chatJenkinsCI(
    frontendDir: 'frontend',
    backendDir: 'backend',
    registry: 'ghcr.io',
    credentialsId: 'ghcr-publish',

    images: [
        [
            image: 'ghcr.io/pslabs2/chat-jenkins-backend',
            context: 'backend'
        ],
        [
            image: 'ghcr.io/pslabs2/chat-jenkins-frontend',
            context: 'frontend'
        ]
    ]
)
